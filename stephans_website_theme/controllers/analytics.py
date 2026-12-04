# -*- coding: utf-8 -*-
"""Public JS-beacon endpoint for verified human traffic and CTA click tracking."""

import hashlib
import json
import logging
import re
import time
from collections import defaultdict
from urllib.parse import urlparse

from odoo import http
from odoo.http import Response, request

_logger = logging.getLogger(__name__)

_BOT_UA_RE = re.compile(
    r"bot|crawl|spider|slurp|bingpreview|facebookexternalhit|whatsapp|telegrambot|"
    r"curl|wget|python|httpie|headless|lighthouse|gtmetrix|pingdom|uptimerobot|"
    r"ahrefs|semrush|mj12bot|dotbot|yandex|baidu|duckduckbot|gptbot|claudebot|"
    r"bytespider|petalbot|meta-externalagent|lightpanda|phantom|selenium|playwright|puppeteer",
    re.I,
)
_PRODUCT_SLUG_ID_RE = re.compile(r"^/shop/(?!category/|page/|cart|checkout|payment|address|wishlist)[^/?#]+-(\d+)$")

# Simple per-worker in-memory rate limiter (max 90 events per 60s per IP)
_RATE_WINDOW = 60.0
_RATE_LIMIT = 90
_RATE_BUCKETS = defaultdict(list)


class StephansHumanAnalyticsController(http.Controller):
    @staticmethod
    def _is_rate_limited(ip_key):
        now = time.monotonic()
        bucket = _RATE_BUCKETS[ip_key]
        cutoff = now - _RATE_WINDOW
        while bucket and bucket[0] < cutoff:
            bucket.pop(0)
        if len(bucket) >= _RATE_LIMIT:
            return True
        bucket.append(now)
        if len(_RATE_BUCKETS) > 5000:
            _RATE_BUCKETS.clear()
        return False

    @staticmethod
    def _clean_str(val, max_len=255):
        if not val:
            return False
        s = str(val).strip()
        return s[:max_len] if s else False

    @staticmethod
    def _resolve_country(headers):
        cc = (headers.get("CF-IPCountry") or "").strip().upper()
        if not cc or len(cc) != 2 or not cc.isalpha() or cc in ("XX", "T1"):
            return False, "Unknown"
        country = request.env["res.country"].sudo().search([("code", "=", cc)], limit=1)
        return cc, (country.name if country else cc)

    @staticmethod
    def _resolve_product_id(path, explicit_tmpl_id=None):
        ProductTmpl = request.env["product.template"].sudo()
        if explicit_tmpl_id:
            try:
                pid = int(explicit_tmpl_id)
                if pid > 0 and ProductTmpl.browse(pid).exists():
                    return pid
            except (TypeError, ValueError):
                pass
        if path:
            m = _PRODUCT_SLUG_ID_RE.match(path)
            if m:
                pid = int(m.group(1))
                if ProductTmpl.browse(pid).exists():
                    return pid
        return False

    @http.route(
        "/stephans/api/track",
        type="http",
        auth="public",
        website=True,
        csrf=False,
        methods=["POST"],
        sitemap=False,
    )
    def track_human_event(self, **kwargs):
        headers = request.httprequest.headers
        ua = headers.get("User-Agent") or ""
        if not ua or _BOT_UA_RE.search(ua):
            return Response(status=204)

        client_ip = (
            headers.get("CF-Connecting-IP")
            or (headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            or request.httprequest.remote_addr
            or "unknown"
        )
        if self._is_rate_limited(client_ip):
            return Response(status=204)

        try:
            raw = request.httprequest.get_data(as_text=True) or "{}"
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                return Response(status=204)
        except Exception:
            return Response(status=204)

        # Require JS execution proof and reject webdriver/headless browsers
        if payload.get("js_ok") != 1 or payload.get("wd"):
            return Response(status=204)

        event_type = payload.get("event_type") or "pageview"
        allowed_events = (
            "pageview", "search", "click",
            "view_category", "view_content", "add_to_cart",
            "initiate_checkout", "purchase", "complete_registration", "schedule",
        )
        if event_type not in allowed_events:
            return Response(status=204)

        path = self._clean_str(payload.get("path"), 255) or "/"
        if path.startswith(("/web", "/odoo", "/longpolling", "/websocket", "/bus")):
            return Response(status=204)

        sid = self._clean_str(payload.get("sid"), 64)
        if not sid:
            day_salt = time.strftime("%Y-%m-%d")
            sid = hashlib.sha256(f"{client_ip}|{ua}|{day_salt}".encode("utf-8", "ignore")).hexdigest()[:24]

        cc, country_name = self._resolve_country(headers)
        device_type = "mobile" if payload.get("device") == "mobile" else "desktop"

        ref_host = "Direct"
        raw_ref = self._clean_str(payload.get("ref"), 500)
        if raw_ref:
            try:
                host = (urlparse(raw_ref).hostname or "").lower()
                if host and "stephanspetstore.co.tz" not in host:
                    ref_host = host[:120]
            except Exception:
                pass

        search_query = self._clean_str(payload.get("q"), 120)
        if search_query:
            search_query = search_query.lower()

        product_id = self._resolve_product_id(path, payload.get("product_id"))
        is_internal = bool(
            request.env.user
            and not request.env.user._is_public()
            and request.env.user.has_group("base.group_user")
        )

        order_ref_id = False
        if payload.get("order_id"):
            try:
                oid = int(payload.get("order_id"))
                if oid > 0 and request.env["sale.order"].sudo().browse(oid).exists():
                    order_ref_id = oid
            except (TypeError, ValueError):
                pass

        pet_category = self._clean_str(payload.get("pet_category"), 32)
        if not pet_category and path.startswith("/christmas/"):
            slug = path.split("/christmas/", 1)[1].split("/", 1)[0]
            if slug in ("dogs", "cats", "small-animals"):
                pet_category = slug

        vals = {
            "event_type": event_type,
            "session_key": sid,
            "country_code": cc or "XX",
            "country_name": country_name,
            "device_type": device_type,
            "path": path,
            "page_title": self._clean_str(payload.get("title"), 180),
            "product_id": product_id,
            "search_query": search_query,
            "cta_target": self._clean_str(payload.get("cta"), 48),
            "cta_label": self._clean_str(payload.get("label"), 120),
            "referrer_host": ref_host,
            "utm_source": self._clean_str(payload.get("utm_source"), 80),
            "utm_medium": self._clean_str(payload.get("utm_medium"), 80),
            "utm_campaign": self._clean_str(payload.get("utm_campaign"), 120),
            "utm_content": self._clean_str(payload.get("utm_content"), 120),
            "utm_term": self._clean_str(payload.get("utm_term"), 120),
            "landing_path": self._clean_str(payload.get("landing_path"), 255),
            "pet_category": pet_category,
            "order_id": order_ref_id,
            "is_internal_user": is_internal,
        }
        wa_clicked = vals["cta_target"] == "whatsapp"
        if wa_clicked:
            request.session["stephans_whatsapp_clicked"] = True
        touch = {
            "source": vals["utm_source"],
            "medium": vals["utm_medium"],
            "campaign": vals["utm_campaign"],
            "content": vals["utm_content"],
            "term": vals["utm_term"],
            "landing_path": vals["landing_path"],
        }
        touch = {key: value for key, value in touch.items() if value}
        if touch:
            first = request.session.get("stephans_utm_first") or touch
            request.session["stephans_utm_first"] = first
            request.session["stephans_utm_last"] = touch
        else:
            first = request.session.get("stephans_utm_first") or {}
        if touch or wa_clicked or event_type == "initiate_checkout":
            order_id = request.session.get("sale_order_id")
            if order_id:
                order = request.env["sale.order"].sudo().browse(order_id).exists()
                if order:
                    order.apply_session_attribution(
                        first=first,
                        last=touch or request.session.get("stephans_utm_last") or {},
                        whatsapp_clicked=wa_clicked,
                        checkout_started=(event_type == "initiate_checkout"),
                    )
        try:
            request.env["stephans.human.event"].sudo().create(vals)
        except Exception as err:
            _logger.warning("Failed to persist human analytics event: %s", err)

        return Response(status=204)
