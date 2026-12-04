# -*- coding: utf-8 -*-
"""Ask Sky welcome panel: campaign banners and live branch status (Dar es Salaam time).

Everything the welcome panel shows comes from this file:
  * BRANCH_HOURS / HOLIDAYS  - opening hours and holiday overrides (keep in sync with
    footer.xml, seo.xml and store_hours_announcement.xml until those read from here too).
  * CAMPAIGNS                - dated banners. A banner with `requires` is only shown when
    that thing really exists in Odoo (e.g. a live promotion), so the assistant never
    advertises an offer we are not running (Terms of Use s.5).
"""
import logging
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import fields, http
from odoo.http import request

_logger = logging.getLogger(__name__)

DAR_TZ = ZoneInfo("Africa/Dar_es_Salaam")
MAX_BANNERS = 3
CLOSING_SOON_MINUTES = 60

# weekday(): Monday=0 ... Sunday=6. Missing weekday = closed.
BRANCH_HOURS = {
    "masaki": {
        "name": "Masaki",
        "url": "/stores/masaki",
        "phone": "+255 786 627 873",
        "hours": {d: (time(9, 0), time(20, 30)) for d in range(0, 6)},
    },
    "mikocheni": {
        "name": "Mikocheni",
        "url": "/stores/mikocheni",
        "phone": "+255 769 324 445",
        "hours": {
            **{d: (time(9, 0), time(20, 30)) for d in range(0, 5)},
            5: (time(10, 0), time(20, 30)),
        },
    },
}

# Holiday overrides for BOTH branches: (open, close) or None when closed.
# Source: store_hours_announcement.xml (December 2026 & New Year).
HOLIDAYS = {
    date(2026, 12, 9): ("Independence & Republic Day", (time(9, 0), time(18, 0))),
    date(2026, 12, 24): ("Christmas Eve", (time(9, 0), time(18, 0))),
    date(2026, 12, 25): ("Christmas Day", None),
    date(2026, 12, 26): ("Boxing Day", None),
    # 27 Dec is a Sunday: already closed by BRANCH_HOURS.
    date(2026, 12, 31): ("New Year's Eve", None),
    date(2027, 1, 1): ("New Year's Day", None),
}

HOLIDAY_POPUP_URL = "/stores?store_hours_preview=1"

# Dated campaigns. Lower `priority` sorts first. Dates are inclusive, Dar es Salaam time.
# `requires`: None, "active_promotion" or "gift_card_program" (see _requirement_met).
CAMPAIGNS = [
    {
        "id": "black-friday-2026",
        "start": date(2026, 11, 27), "end": date(2026, 11, 30),
        "requires": "active_promotion",
        "priority": 10, "theme": "night", "icon": "tag",
        "eyebrow": "Black Friday weekend",
        "title": "Savings on your pet's favourites",
        "subtitle": "Limited-time offers on selected products while stocks last.",
        "cta": "Shop the offers", "url": "/shop",
    },
    {
        "id": "uhuru-2026",
        "start": date(2026, 12, 6), "end": date(2026, 12, 9),
        "requires": None,
        "priority": 5, "theme": "green", "icon": "calendar",
        "eyebrow": "Wednesday 9 December",
        "title": "Uhuru Day: open 9 AM - 6 PM",
        "subtitle": "Both branches keep shorter hours for Independence & Republic Day.",
        "cta": "See holiday hours", "url": HOLIDAY_POPUP_URL,
    },
    {
        "id": "gift-card-xmas-2026",
        "start": date(2026, 12, 1), "end": date(2026, 12, 24),
        "requires": "gift_card_program",
        "priority": 20, "theme": "navy", "icon": "gift",
        "eyebrow": "Stephan's gift card",
        "title": "Let them choose the perfect treat",
        "subtitle": "The easy gift for every pet parent - food, toys or grooming.",
        "cta": "Buy a gift card", "url": "/shop?search=gift+card",
    },
    {
        # Fallback gifting banner while no gift card product exists.
        "id": "xmas-gifts-2026",
        "start": date(2026, 12, 1), "end": date(2026, 12, 24),
        "requires": "no_gift_card_program",
        "priority": 20, "theme": "red", "icon": "gift",
        "eyebrow": "Christmas for pets",
        "title": "Treats & toys under the tree",
        "subtitle": "Spoil the furry family this Christmas - delivered across Dar.",
        "cta": "Shop gifts", "url": "/shop?search=toy",
    },
    {
        "id": "holiday-hours-2026",
        "start": date(2026, 12, 10), "end": date(2027, 1, 1),
        "requires": None,
        "priority": 15, "theme": "gold", "icon": "calendar",
        "eyebrow": "December & New Year",
        "title": "Holiday store hours",
        "subtitle": "Closed 25-27 Dec, 31 Dec and 1 Jan. The online shop stays open.",
        "cta": "See all dates", "url": HOLIDAY_POPUP_URL,
    },
    {
        "id": "new-year-paw-points-2027",
        "start": date(2027, 1, 2), "end": date(2027, 1, 31),
        "requires": None,
        "priority": 30, "theme": "navy", "icon": "paw",
        "eyebrow": "New year, new routine",
        "title": "Earn Paw Points on every order",
        "subtitle": "Sign in with WhatsApp in seconds - no password needed.",
        "cta": "Join Paw Points", "url": "/web/login/whatsapp",
        "signed_out_only": True,
    },
    {
        # Long rains (masika) bring a spike in ticks and fleas. Category link only -
        # dosing questions go to a vet or our team, never to a banner.
        "id": "tick-season-2027",
        "start": date(2027, 3, 1), "end": date(2027, 5, 31),
        "requires": None,
        "priority": 25, "theme": "green", "icon": "shield",
        "eyebrow": "Rainy season",
        "title": "Tick & flea season is here",
        "subtitle": "Protect your pet through the long rains. Ask us about the right product.",
        "cta": "Tick & flea care", "url": "/shop?search=tick",
    },
]

# Always-on banners used to fill the carousel when fewer campaigns are live.
EVERGREEN = [
    {
        "id": "free-delivery", "priority": 90, "theme": "navy", "icon": "truck",
        "eyebrow": "Dar es Salaam delivery",
        "title": "Free delivery over TZS 100,000",
        "subtitle": "Pet essentials brought to your door across Dar.",
        "cta": "Delivery details", "url": "/delivery",
    },
    {
        "id": "grooming", "priority": 91, "theme": "gold", "icon": "scissors",
        "eyebrow": "Grooming studio",
        "title": "A fresh groom, booked in a minute",
        "subtitle": "Calm, careful grooming for dogs, cats and small pets.",
        "cta": "Book grooming", "url": "/grooming",
    },
    {
        "id": "paw-points", "priority": 92, "theme": "green", "icon": "paw",
        "eyebrow": "Paw Points",
        "title": "Every purchase earns rewards",
        "subtitle": "Sign in with WhatsApp to collect and spend Paw Points.",
        "cta": "Sign in", "url": "/web/login/whatsapp",
        "signed_out_only": True,
    },
]

PUBLIC_BANNER_KEYS = ("id", "theme", "icon", "eyebrow", "title", "subtitle", "cta", "url")


def _now_dar():
    return datetime.now(DAR_TZ)


def _fmt_time(t):
    hour = t.hour % 12 or 12
    suffix = "AM" if t.hour < 12 else "PM"
    return f"{hour}:{t.minute:02d} {suffix}" if t.minute else f"{hour} {suffix}"


def _hours_for(branch, day):
    """Return (open, close, holiday_label) for a branch on a date; open/close None when closed."""
    if day in HOLIDAYS:
        label, slot = HOLIDAYS[day]
        return (slot[0], slot[1], label) if slot else (None, None, label)
    slot = BRANCH_HOURS[branch]["hours"].get(day.weekday())
    return (slot[0], slot[1], None) if slot else (None, None, None)


def _next_opening(branch, now):
    for offset in range(1, 15):
        day = now.date() + timedelta(days=offset)
        opens, _closes, _label = _hours_for(branch, day)
        if opens:
            when = "tomorrow" if offset == 1 else f"{day:%a} {day.day} {day:%b}"
            return f"Opens {when} at {_fmt_time(opens)}"
    return "Opening hours to be confirmed"


def branch_status(now=None):
    now = now or _now_dar()
    today = now.date()
    current = now.time()
    statuses = []
    for key, branch in BRANCH_HOURS.items():
        opens, closes, holiday = _hours_for(key, today)
        state, detail = "closed", ""
        if opens and opens <= current < closes:
            minutes_left = (datetime.combine(today, closes) - datetime.combine(today, current)).seconds // 60
            state = "closing" if minutes_left <= CLOSING_SOON_MINUTES else "open"
            detail = f"Open until {_fmt_time(closes)}"
        elif opens and current < opens:
            detail = f"Opens today at {_fmt_time(opens)}"
        else:
            detail = _next_opening(key, now)
        if holiday and not opens:
            detail = f"Closed for {holiday}. {_next_opening(key, now)}"
        elif holiday:
            detail = f"{holiday} hours. {detail}"
        statuses.append({
            "id": key, "name": branch["name"], "url": branch["url"],
            "state": state, "detail": detail,
        })
    return statuses


def _greeting_line(statuses):
    open_count = sum(1 for s in statuses if s["state"] in ("open", "closing"))
    if open_count == len(statuses):
        return "Both branches are open. How can I help you and your pet today?"
    if open_count:
        return "One branch is open now. How can I help you and your pet today?"
    return ("Our branches are closed right now, but I can still help you shop. "
            "Our team replies on WhatsApp when we open.")


# Odoo installs a default "Gift Cards" programme whose product costs 50 (i.e. TZS 50), so an
# active programme alone does not mean we sell gift cards. Require a real, published product.
MIN_GIFT_CARD_PRICE_TZS = 10000.0


def _sellable_gift_card_exists(Program):
    for program in Program.search([("program_type", "=", "gift_card"), ("active", "=", True)]):
        products = program.rule_ids.mapped("product_ids")
        for product in products:
            tmpl = product.product_tmpl_id
            if (tmpl.sale_ok and getattr(tmpl, "is_published", False)
                    and tmpl.list_price >= MIN_GIFT_CARD_PRICE_TZS):
                return True
    return False


def _requirement_met(requirement, env, today):
    if not requirement:
        return True
    if "loyalty.program" not in env:
        return requirement == "no_gift_card_program"
    Program = env["loyalty.program"].sudo()
    if requirement in ("gift_card_program", "no_gift_card_program"):
        exists = _sellable_gift_card_exists(Program)
        return exists if requirement == "gift_card_program" else not exists
    if requirement == "active_promotion":
        domain = [
            ("active", "=", True),
            ("program_type", "in", ("promotion", "promo_code", "buy_x_get_y", "coupons", "next_order_coupons")),
            "|", ("date_from", "=", False), ("date_from", "<=", today),
            "|", ("date_to", "=", False), ("date_to", ">=", today),
        ]
        return bool(Program.search_count(domain))
    _logger.warning("Unknown Ask Sky banner requirement: %s", requirement)
    return False


def _closure_banner(today):
    holiday = HOLIDAYS.get(today)
    if not holiday or holiday[1]:
        return None
    return {
        "id": f"closed-{today.isoformat()}", "priority": 0, "theme": "red", "icon": "calendar",
        "eyebrow": f"{holiday[0]} - branches closed",
        "title": "We're closed today, the shop isn't",
        "subtitle": "Order online now. Holiday delivery times may vary - confirm urgent orders on WhatsApp.",
        "cta": "Shop online", "url": "/shop",
    }


def active_banners(env, now=None, signed_in=False):
    today = (now or _now_dar()).date()
    picked = []
    closure = _closure_banner(today)
    if closure:
        picked.append(closure)
    for campaign in CAMPAIGNS:
        if not (campaign["start"] <= today <= campaign["end"]):
            continue
        if signed_in and campaign.get("signed_out_only"):
            continue
        # On full-closure days the closure banner replaces the generic holiday-hours one.
        if closure and campaign["id"].startswith("holiday-hours"):
            continue
        try:
            if _requirement_met(campaign.get("requires"), env, today):
                picked.append(campaign)
        except Exception:  # never let a bad lookup break the assistant
            _logger.exception("Ask Sky banner requirement check failed for %s", campaign["id"])
    for banner in EVERGREEN:
        if signed_in and banner.get("signed_out_only"):
            continue
        picked.append(banner)
    picked.sort(key=lambda b: b["priority"])
    return [{k: b[k] for k in PUBLIC_BANNER_KEYS} for b in picked[:MAX_BANNERS]]


class StephansAskSky(http.Controller):

    @http.route("/stephans/api/sky/welcome", type="http", auth="public", website=True,
                methods=["GET"], csrf=False, sitemap=False)
    def sky_welcome(self, **kw):
        now = _now_dar()
        user = request.env.user
        signed_in = not user._is_public()
        statuses = branch_status(now)
        payload = {
            "greeting": "Karibu! I'm Sky.",
            "summary": _greeting_line(statuses),
            "branches": statuses,
            "banners": active_banners(request.env, now, signed_in=signed_in),
            "account": {"signed_in": signed_in},
            "generated_at": fields.Datetime.to_string(now.replace(tzinfo=None)),
        }
        if signed_in:
            partner = user.partner_id
            payload["account"]["first_name"] = (partner.name or "").split(" ")[0]
            payload["account"]["paw_points"] = self._paw_points(partner)
        else:
            payload["account"]["login_url"] = "/web/login/whatsapp"
        response = request.make_json_response(payload)
        # Personalised for signed-in customers and time-sensitive for everyone.
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @staticmethod
    def _paw_points(partner):
        if "loyalty.card" not in request.env:
            return None
        cards = request.env["loyalty.card"].sudo().search([
            ("partner_id", "=", partner.commercial_partner_id.id),
            ("program_id.program_type", "=", "loyalty"),
            ("program_id.active", "=", True),
        ])
        return int(sum(cards.mapped("points"))) if cards else 0
