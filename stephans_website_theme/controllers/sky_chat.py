# -*- coding: utf-8 -*-
"""Ask Sky Phase 2 — Grounded Gemini Shopping Assistant (/sky/chat & /sky/feedback).

Design & Safety:
- Reuses the existing Gemini API key (stephans_product_ai_enrich.gemini_api_key / gemini.api_key).
- Grounded strictly in live Odoo catalog, grooming prices, store/delivery facts, and (for
  signed-in users only) order status. Never sends customer PII to Gemini.
- Products marked x_is_vet_medicine or flea/tick/dewormer queries never receive dosing advice.
- Per-visitor sliding-window rate limit (20 req / 5 min) and 500-char message cap.
"""

import json
import logging
import re
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque

from odoo import http
from odoo.http import request

from . import sky as sky_hours

_logger = logging.getLogger(__name__)

# In-memory sliding-window rate limiter (per IP/session): max 20 messages per 5 minutes
_RATE_BUCKETS = defaultdict(deque)
_RATE_MAX = 20
_RATE_WINDOW = 300.0
_RATE_MAX_KEYS = 5000
_MAX_MSG_LEN = 500
# Cost guard: max Gemini calls per worker per hour (multiply by worker count for the site total).
_AI_MAX_CALLS_PER_HOUR = 300
_AI_CALLS = deque()
# Total time allowed across the model fallback cascade, so one chat can't hold a worker ~50s.
_AI_TOTAL_DEADLINE = 15.0

_SW_HINTS = (
    "habari", "mambo", "shikamoo", "asante", "mbwa", "paka", "chakula",
    "kuogesha", "kunyoa", "bei", "duka", "maduka", "masaa", "saa",
    "usafiri", "kupeleka", "viroboto", "kupe", "dawa", "mchanga",
    "msaada", "wapi", "ngapi", "ninataka", "naomba", "tafuta", "kamba",
    "bakuli", "oda", "chini", "zaidi", "bure", "ndio", "hapana",
)

_SW_TO_EN = (
    (r"\bchakula\s+cha\s+mbwa\b", "dog food"),
    (r"\bchakula\s+cha\s+paka\b", "cat food"),
    (r"\bmchanga\s+wa\s+paka\b", "cat litter"),
    (r"\bdawa\s+ya\s+minyoo\b", "dewormer"),
    (r"\bviroboto\b", "flea"),
    (r"\bkupe\b", "tick"),
    (r"\bmbwa\b", "dog"),
    (r"\bpaka\b", "cat"),
    (r"\bchakula\b", "food"),
    (r"\bmchanga\b", "litter"),
    (r"\bkamba\b", "leash"),
    (r"\bbakuli\b", "bowl"),
    (r"\bmichezo\b", "toy"),
)

_STOP_WORDS = re.compile(
    r"\b(find|show|me|best|good|for|my|the|a|an|some|buy|where|can|i|get|want|need|"
    r"looking|price|of|please|under|below|less|than|tzs|tsh|shs|naomba|ninataka|"
    r"tafuta|nipatie|ya|cha|wa|za|kwa|na|chini)\b",
    re.IGNORECASE,
)

_STORE_FACTS = (
    "Store 1 - Masaki: 11 Slipway Road, Dar es Salaam. Phone: +255 786 627 873. "
    "Hours: Monday-Saturday 9:00 AM - 8:30 PM; Sunday Closed (delivery available).\n"
    "Store 2 - Mikocheni: 59 Mikocheni A, Dar es Salaam. Phone: +255 769 324 445. "
    "Hours: Monday-Friday 9:00 AM - 8:30 PM, Saturday 10:00 AM - 8:30 PM; Sunday Closed.\n"
    "Delivery - Dar es Salaam: Same-day delivery in 2-4 hours for orders confirmed before 5:00 PM. "
    "Free delivery in Dar es Salaam on orders over TZS 100,000.\n"
    "Delivery - Upcountry (Arusha, Dodoma, Mwanza, Morogoro, Zanzibar & other regions): "
    "Dispatched via bus/courier; customer pays bus/courier fee on collection (TZS 0 added at checkout).\n"
    "Payments: Prepaid online via Selcom Mobile Money (M-Pesa, Mixx by Yas, Airtel Money, Halopesa), "
    "Visa/Mastercard, and Sky Wallet. No Cash on Delivery.\n"
    "Returns: Unopened items in original sealed packaging within 7 days. "
    "WhatsApp support: +255 769 324 445."
)


class StephansSkyChatController(http.Controller):

    @staticmethod
    def _is_swahili(text):
        lower = (text or "").lower()
        return any(re.search(rf"\b{w}\b", lower) for w in _SW_HINTS)

    @staticmethod
    def _client_key():
        # Keyed on the visitor's IP only. The session id must NOT be part of the key:
        # a client that sends no cookie gets a fresh public session on every request,
        # which made the old ip:sid key unlimited. Traffic arrives via Cloudflare tunnel
        # -> nginx, so prefer Cloudflare's client-IP header.
        headers = request.httprequest.headers
        return (headers.get("CF-Connecting-IP") or request.httprequest.remote_addr or "unknown").strip()

    @classmethod
    def _check_rate_limit(cls):
        now = time.monotonic()
        if len(_RATE_BUCKETS) > _RATE_MAX_KEYS:
            # Drop idle visitors so the per-worker dict cannot grow without bound.
            for k in [k for k, b in _RATE_BUCKETS.items() if not b or now - b[-1] > _RATE_WINDOW]:
                del _RATE_BUCKETS[k]
        bucket = _RATE_BUCKETS[cls._client_key()]
        while bucket and now - bucket[0] > _RATE_WINDOW:
            bucket.popleft()
        if len(bucket) >= _RATE_MAX:
            return False
        bucket.append(now)
        return True

    @staticmethod
    def _ai_budget_available():
        """Per-worker hourly ceiling on paid Gemini calls; over it, Sky uses the free catalog fallback."""
        now = time.monotonic()
        while _AI_CALLS and now - _AI_CALLS[0] > 3600.0:
            _AI_CALLS.popleft()
        if len(_AI_CALLS) >= _AI_MAX_CALLS_PER_HOUR:
            return False
        _AI_CALLS.append(now)
        return True

    @staticmethod
    def _extract_max_budget(text):
        m = re.search(r"(?:under|below|max|chini\s+ya|<)\s*(?:tzs|tsh)?\s*([\d,]+)(k)?", text or "", re.I)
        if not m:
            return None
        raw = m.group(1).replace(",", "")
        if not raw.isdigit():
            return None
        val = int(raw)
        if m.group(2) or val < 1000:
            val *= 1000
        return float(val)

    @classmethod
    def _search_products(cls, query, limit=4):
        q = (query or "").strip()
        for pat, rep in _SW_TO_EN:
            q = re.sub(pat, rep, q, flags=re.IGNORECASE)
        max_price = cls._extract_max_budget(q)
        cleaned = _STOP_WORDS.sub(" ", q)
        cleaned = re.sub(r"[\d,]+k?\b", " ", cleaned)
        tokens = [t.strip(".,!?()[]'\"") for t in cleaned.split() if len(t.strip(".,!?()[]'\"")) >= 2]
        if not tokens:
            return []

        Product = request.env["product.template"].sudo()
        has_search_idx = "x_search_index" in Product._fields
        base_domain = [("website_published", "=", True), ("sale_ok", "=", True)]
        if max_price:
            base_domain.append(("list_price", "<=", max_price))

        # Try matching all tokens first, then progressive fallback to top tokens
        products = Product.browse()
        for tok_subset in (tokens[:4], tokens[:2], tokens[:1]):
            dom = list(base_domain)
            for t in tok_subset:
                if has_search_idx:
                    dom.extend(["|", "|", ("name", "ilike", t), ("default_code", "ilike", t), ("x_search_index", "ilike", t)])
                else:
                    dom.extend(["|", ("name", "ilike", t), ("default_code", "ilike", t)])
            products = Product.search(dom, limit=16)
            if products:
                break

        if not products:
            return []

        currency = request.env.company.currency_id
        scored = []
        for p in products:
            name_l = (p.name or "").lower()
            score = sum(3 for t in tokens if t.lower() in name_l)
            variant = p.product_variant_id
            qty = float(getattr(variant or p, "free_qty", getattr(p, "qty_available", 0.0)) or 0.0)
            is_storable = getattr(p, "is_storable", getattr(p, "type", "consu") == "product")
            in_stock = True if not is_storable else qty > 0
            if in_stock:
                score += 2
            scored.append((score, p, variant, qty, is_storable, in_stock))

        scored.sort(key=lambda x: (-x[0], x[1].list_price))
        results = []
        for _, p, variant, qty, is_storable, in_stock in scored[:limit]:
            results.append({
                "id": p.id,
                "product_id": variant.id if variant else p.id,
                "name": p.name,
                "price": p.list_price,
                "price_formatted": currency.format(p.list_price) if currency else f"{p.list_price:,.0f} TZS",
                "url": p.website_url or f"/shop/product/{p.id}",
                "image_url": f"/web/image/product.template/{p.id}/image_128",
                "in_stock": in_stock,
                "qty_available": int(max(0, qty)) if is_storable else None,
                "is_vet_medicine": bool(getattr(p, "x_is_vet_medicine", False)),
                "ingredients": (getattr(p, "x_key_ingredients", "") or "")[:120],
                "form": (getattr(p, "x_packaging_form", "") or "")[:60],
            })
        return results

    @staticmethod
    def _live_hours_context():
        now = sky_hours._now_dar()
        lines = [f"Now in Dar es Salaam: {now:%A %d %B %Y, %H:%M}."]
        lines += [f"{s['name']}: {s['state']} - {s['detail']}" for s in sky_hours.branch_status(now)]
        upcoming = [
            f"{day:%a %d %b}: {label} - " + (f"{sky_hours._fmt_time(slot[0])}-{sky_hours._fmt_time(slot[1])}" if slot else "both branches closed")
            for day, (label, slot) in sorted(sky_hours.HOLIDAYS.items())
            if 0 <= (day - now.date()).days <= 45
        ]
        if upcoming:
            lines.append("Holiday hours (override normal hours): " + "; ".join(upcoming))
        return "\n".join(lines)

    @staticmethod
    def _get_grooming_summary():
        if "grooming.price" not in request.env:
            return "Grooming available at Masaki and Mikocheni (/grooming)."
        lines = []
        for rec in request.env["grooming.price"].sudo().search([], order="service_id, species, size_category"):
            svc = rec.service_id.name if rec.service_id else "Package"
            lines.append(f"{svc} | {rec.species} | {rec.size_category}: TZS {rec.price:,.0f}")
        return "\n".join(lines[:20]) if lines else "Book grooming at /grooming."

    @staticmethod
    def _get_signed_in_orders():
        if request.env.user._is_public():
            return None
        partner = request.env.user.partner_id.commercial_partner_id
        orders = request.env["sale.order"].sudo().search(
            [("partner_id", "child_of", partner.id), ("state", "in", ("sale", "done", "sent"))],
            order="date_order desc",
            limit=3,
        )
        if not orders:
            return "No confirmed orders found for this account."
        state_labels = {"sent": "Quotation Sent", "sale": "Confirmed", "done": "Completed"}
        out = []
        for o in orders:
            delivery_state = ""
            if o.picking_ids:
                p_states = set(o.picking_ids.mapped("state"))
                if "done" in p_states and p_states == {"done"}:
                    delivery_state = " (Delivered)"
                elif "assigned" in p_states:
                    delivery_state = " (Ready for dispatch)"
            out.append(f"{o.name}: {state_labels.get(o.state, o.state)}{delivery_state} — TZS {o.amount_total:,.0f}")
        return "\n".join(out)

    @staticmethod
    def _call_gemini(system_prompt, user_payload):
        icp = request.env["ir.config_parameter"].sudo()
        api_key = (
            icp.get_param("stephans_product_ai_enrich.gemini_api_key")
            or icp.get_param("gemini.api_key")
            or ""
        ).strip()
        if not api_key:
            return None

        configured_model = (icp.get_param("stephans_product_ai_enrich.gemini_model") or "").strip()
        retired = {"gemini-1.5-flash", "gemini-1.5-pro", "gemini-2.0-flash", "gemini-2.5-flash", "gemini-2.5-pro", "gemini-3.5-flash"}
        models = []
        if configured_model and configured_model not in retired:
            models.append(configured_model)
        for m in ("gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest"):
            if m not in models:
                models.append(m)

        req_body = json.dumps({
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_payload}]}],
            "generationConfig": {
                "temperature": 0.25,
                "maxOutputTokens": 450,
                "responseMimeType": "application/json",
            },
        }).encode("utf-8")

        deadline = time.monotonic() + _AI_TOTAL_DEADLINE
        for model_name in models:
            remaining = deadline - time.monotonic()
            if remaining < 2.0:
                _logger.warning("Ask Sky Gemini cascade hit the %ss deadline", _AI_TOTAL_DEADLINE)
                break
            # Key goes in a header, not the URL, so it can't leak into proxy/error logs.
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            req = urllib.request.Request(
                url, data=req_body, method="POST",
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            )
            try:
                with urllib.request.urlopen(req, timeout=min(12.0, remaining)) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                text = raw["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(text)
                if isinstance(parsed, dict) and parsed.get("reply"):
                    return parsed
            except (urllib.error.HTTPError, urllib.error.URLError, KeyError, ValueError, TimeoutError) as err:
                _logger.warning("Ask Sky Gemini model %s failed: %s", model_name, err)
                continue
        return None

    @http.route("/sky/chat", type="http", auth="public", website=True, csrf=False, methods=["POST"])
    def sky_chat(self, **kw):
        if not self._check_rate_limit():
            return request.make_json_response(
                {"ok": False, "error": "rate_limit", "reply": "You're sending messages too quickly. Please wait a minute and try again."},
                status=429,
            )

        body = {}
        if request.httprequest.data:
            try:
                body = json.loads(request.httprequest.data.decode("utf-8"))
            except Exception:
                body = {}
        message = (body.get("message") or kw.get("message") or "").strip()[:_MAX_MSG_LEN]
        if not message:
            return request.make_json_response({"ok": False, "error": "empty_message"}, status=400)

        history = body.get("history") or []
        safe_history = []
        if isinstance(history, list):
            for turn in history[-6:]:
                if isinstance(turn, dict) and turn.get("role") in ("user", "bot") and turn.get("text"):
                    safe_history.append({"role": turn["role"], "text": str(turn["text"])[:200]})

        sw = self._is_swahili(message)
        q_lower = message.lower()

        is_order_query = bool(re.search(r"\b(order|track|status|oda|mzigo)\b", q_lower))
        is_grooming_query = bool(re.search(r"\b(groom|grooming|appointment|kuogesha|kunyoa|saluni|bath|haircut)\b", q_lower))
        is_store_only = bool(re.search(r"\b(store|stores|location|hours|open|masaki|mikocheni|duka|maduka|masaa|wapi)\b", q_lower)) and not bool(re.search(r"\b(buy|food|litter|flea|tick|chakula|mchanga|dawa|toy|leash)\b", q_lower))
        is_delivery_only = bool(re.search(r"\b(deliver|delivery|shipping|courier|usafiri|kupeleka|mikoani)\b", q_lower)) and not bool(re.search(r"\b(food|litter|flea|tick|chakula|mchanga|dawa)\b", q_lower))
        is_vet_query = bool(re.search(r"\b(flea|tick|bravecto|nexgard|deworm|worm|medicine|viroboto|kupe|minyoo|dawa)\b", q_lower))

        products = []
        if not (is_order_query or is_grooming_query or is_store_only or is_delivery_only):
            products = self._search_products(message, limit=4)

        order_context = None
        if is_order_query:
            order_context = self._get_signed_in_orders()
            if order_context is None:
                reply = (
                    "Tafadhali ingia kwenye akaunti yako kwa WhatsApp ili kuona hali ya oda zako: /web/login/whatsapp"
                    if sw else
                    "Please sign in with WhatsApp to check your order status: /web/login/whatsapp"
                )
                return request.make_json_response({
                    "ok": True,
                    "reply": reply,
                    "products": [],
                    "followups": ["Delivery in Dar", "Store hours", "Book grooming"] if not sw else ["Usafiri Dar", "Masaa ya duka", "Weka miadi ya grooming"],
                    "vet_warning": False,
                    "ai_powered": False,
                })

        tool_context = {
            "language": "Swahili" if sw else "English",
            "store_and_delivery_facts": _STORE_FACTS,
            # Live, holiday-aware status from the same source as the welcome panel
            # (controllers/sky.py), so Sky never quotes normal hours on a closure day.
            "branch_status_right_now": self._live_hours_context(),
            "matched_products": [
                {
                    "product_id": p["product_id"],
                    "name": p["name"],
                    "price": p["price_formatted"],
                    "in_stock": p["in_stock"],
                    "is_vet_medicine": p["is_vet_medicine"],
                    "ingredients": p["ingredients"],
                    "form": p["form"],
                }
                for p in products
            ],
        }
        if is_grooming_query:
            tool_context["grooming_prices"] = self._get_grooming_summary()
        if order_context:
            tool_context["customer_recent_orders"] = order_context

        system_prompt = (
            "You are Sky, the helpful shopping assistant for Stephan's Pet Store in Dar es Salaam, Tanzania. "
            "Respond strictly in the customer's language (Swahili if they wrote Swahili, otherwise English). "
            "RULES:\n"
            "1. ONLY state product names, prices, stock, store hours, grooming prices, or delivery policies present in the provided JSON context. Never invent products, prices, or discounts.\n"
            "2. If matched_products is empty for a product request, say plainly that no exact match was found and suggest browsing /shop or chatting on WhatsApp.\n"
            "3. For any product with is_vet_medicine=true or any flea/tick/deworming/medicine question, NEVER give dosing instructions; tell the customer to consult a vet or our team on WhatsApp.\n"
            "4. Keep replies concise (2-4 short sentences max), friendly, and plain text (no HTML).\n"
            "5. Return strict JSON with keys:\n"
            '   - "reply": string\n'
            '   - "product_reasons": object mapping string product_id to a short <=10-word "Why this?" reason\n'
            '   - "followups": array of 2-3 short clickable follow-up prompts in the customer\'s language.'
        )

        user_payload = json.dumps({
            "conversation_history": safe_history,
            "customer_message": message,
            "grounded_data": tool_context,
        }, ensure_ascii=False)

        ai_res = self._call_gemini(system_prompt, user_payload) if self._ai_budget_available() else None
        vet_warning = is_vet_query or any(p["is_vet_medicine"] for p in products)

        if ai_res:
            reasons = ai_res.get("product_reasons") if isinstance(ai_res.get("product_reasons"), dict) else {}
            for p in products:
                why = reasons.get(str(p["product_id"])) or reasons.get(str(p["id"])) or ""
                p["why_this"] = str(why)[:90]
            followups = [str(f)[:50] for f in (ai_res.get("followups") or []) if f][:3]
            return request.make_json_response({
                "ok": True,
                "reply": str(ai_res.get("reply", "")).strip(),
                "products": products,
                "followups": followups,
                "vet_warning": vet_warning,
                "ai_powered": True,
            })

        # Graceful fallback if Gemini is unavailable
        return request.make_json_response({
            "ok": False,
            "fallback": True,
            "products": products,
            "vet_warning": vet_warning,
        })

    @http.route("/sky/feedback", type="http", auth="public", website=True, csrf=False, methods=["POST"])
    def sky_feedback(self, **kw):
        body = {}
        if request.httprequest.data:
            try:
                body = json.loads(request.httprequest.data.decode("utf-8"))
            except Exception:
                body = {}
        vote = body.get("vote")
        if vote not in ("up", "down"):
            return request.make_json_response({"ok": False}, status=400)
        query = str(body.get("query") or "")[:200]
        reply_snippet = str(body.get("reply") or "")[:200]
        _logger.info("ASK_SKY_FEEDBACK vote=%s query=%r reply=%r", vote, query, reply_snippet)
        return request.make_json_response({"ok": True})
