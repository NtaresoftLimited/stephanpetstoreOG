# -*- coding: utf-8 -*-
import base64
import logging
import re
from zoneinfo import ZoneInfo

from odoo import fields
from odoo.http import request, route

from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager

_logger = logging.getLogger(__name__)

DAR_TZ = ZoneInfo("Africa/Dar_es_Salaam")
# Paw Points rules (data/loyalty_data.xml): 100 points = one TSh 5,000 voucher.
VOUCHER_POINTS = 100
VOUCHER_VALUE_TSH = 5000
RECENT_ACTIVITY_LIMIT = 3


def _normalise_tz_phone(raw):
    """Return (+255XXXXXXXXX E.164, '+255 7XX XXX XXX' display) or (None, None).

    Same rules as the grooming booking form: 07.../06... and 7.../6... become +255.
    Non-Tanzanian international numbers are kept as +<digits>.
    """
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10 and digits[0] == "0" and digits[1] in "67":
        digits = "255" + digits[1:]
    elif len(digits) == 9 and digits[0] in "67":
        digits = "255" + digits
    if not 9 <= len(digits) <= 15:
        return None, None
    e164 = "+" + digits
    if digits.startswith("255") and len(digits) == 12:
        return e164, f"+255 {digits[3:6]} {digits[6:9]} {digits[9:]}"
    return e164, e164


class SkyWalletPortal(CustomerPortal):

    def _sky_wallet_partner_ids(self):
        partner = request.env.user.partner_id
        return list({partner.id, partner.commercial_partner_id.id})

    def _prepare_portal_counter_values(self, counter):
        if counter == "sky_wallet_count":
            # Always return count so the Sky Wallet & Paw Points card is permanently visible on /my
            return "res.partner", [("id", "=", request.env.user.partner_id.id)], "sudo"
        return super()._prepare_portal_counter_values(counter)

    def _sky_wallet_points_cards(self):
        today = fields.Date.context_today(request.env.user)
        return request.env["loyalty.card"].sudo().search([
            ("partner_id", "in", self._sky_wallet_partner_ids()),
            ("program_id.active", "=", True),
            ("program_id.program_type", "=", "loyalty"),
            "|", ("expiration_date", "=", False), ("expiration_date", ">=", today),
        ])

    def _prepare_portal_layout_values(self):
        values = super()._prepare_portal_layout_values()
        partner_ids = self._sky_wallet_partner_ids()
        points_cards = self._sky_wallet_points_cards()
        paw_points = sum(c.points for c in points_cards) if points_cards else 0.0

        wallet = None
        if hasattr(request.env["pos.wallet"], "_sky_wallet_for_partner"):
            wallet = request.env["pos.wallet"]._sky_wallet_for_partner(request.env.user.partner_id)

        pets_count = 0
        if "grooming.pet" in request.env:
            pets_count = request.env["grooming.pet"].sudo().search_count([("partner_id", "in", partner_ids)])

        upcoming_appt = False
        if "grooming.appointment" in request.env:
            upcoming_appt = request.env["grooming.appointment"].sudo().search([
                ("partner_id", "in", partner_ids),
                ("appointment_date", ">=", fields.Datetime.now()),
                ("state", "not in", ("cancelled", "completed")),
            ], order="appointment_date asc", limit=1)

        # 100 points = 5,000 TZS (50 TZS per point)
        paw_points_value = int(paw_points * 50)
        progress_remainder = paw_points % 100
        paw_points_to_next = int(100 - progress_remainder) if progress_remainder > 0 else 100
        paw_points_progress = min(100, int((progress_remainder / 100.0) * 100)) if progress_remainder > 0 else (100 if paw_points > 0 and progress_remainder == 0 else 0)

        values.update({
            "paw_points": paw_points,
            "paw_points_formatted": f"{int(paw_points):,}" if paw_points == int(paw_points) else f"{paw_points:,.1f}",
            "paw_points_value": f"{paw_points_value:,}",
            "paw_points_progress": paw_points_progress,
            "paw_points_to_next": paw_points_to_next,
            "wallet": wallet,
            "wallet_balance_formatted": f"TZS {int(wallet.amount):,}" if wallet and wallet.amount else "TZS 0",
            "wallet_amount_only": f"{int(wallet.amount):,}" if wallet and wallet.amount else "0",
            "pets_count": pets_count,
            "upcoming_appointment": upcoming_appt,
        })
        return values

    # ------------------------------------------------------------------
    # /my account dashboard (Option 1 "Card" layout)
    # ------------------------------------------------------------------
    @route()
    def home(self, **kw):
        response = super().home(**kw)
        # The portal home is rendered lazily, so these values reach portal.portal_my_home.
        # They are only computed here (not in the shared layout values) because the QR
        # image is generated per request.
        qcontext = getattr(response, "qcontext", None)
        if qcontext is not None:
            try:
                qcontext.update(self._stephans_account_values(qcontext))
            except Exception:
                # Never break the account page because of the dashboard extras.
                _logger.exception("Stephan's account dashboard values failed")
        return response

    def _stephans_account_values(self, qcontext):
        user = request.env.user
        partner = user.partner_id
        points = float(qcontext.get("paw_points") or 0.0)
        vouchers = int(points // VOUCHER_POINTS)

        phone_raw = partner.phone or (partner.mobile if "mobile" in partner._fields else "") or ""
        phone_e164, phone_display = _normalise_tz_phone(phone_raw)
        till_qr = None
        if phone_e164:
            try:
                png = request.env["ir.actions.report"].barcode(
                    "QR", phone_e164, width=240, height=240, barLevel="M", quiet=False,
                )
                till_qr = "data:image/png;base64," + base64.b64encode(png).decode()
            except Exception:
                _logger.exception("Could not render the till QR code")

        return {
            "account_first_name": (partner.name or user.name or "").split(" ")[0],
            "account_initial": ((partner.name or user.name or "?").strip()[:1] or "?").upper(),
            "paw_vouchers": vouchers,
            "paw_vouchers_value": f"{vouchers * VOUCHER_VALUE_TSH:,}",
            "paw_voucher_value": f"{VOUCHER_VALUE_TSH:,}",
            "till_phone_display": phone_display,
            "till_qr": till_qr,
            "paw_activity": self._stephans_recent_activity(),
            "next_groom": self._stephans_next_groom(qcontext.get("upcoming_appointment")),
        }

    def _stephans_recent_activity(self):
        cards = self._sky_wallet_points_cards()
        if not cards or "loyalty.history" not in request.env:
            return []
        rows = []
        history = request.env["loyalty.history"].sudo().search(
            [("card_id", "in", cards.ids)], order="create_date desc, id desc", limit=RECENT_ACTIVITY_LIMIT,
        )
        for line in history:
            net = (line.issued or 0.0) - (line.used or 0.0)
            if not net:
                continue
            if net < 0:
                used = int(round(line.used or 0))
                title = (f"Voucher used: TSh {used // VOUCHER_POINTS * VOUCHER_VALUE_TSH:,} off"
                         if used and used % VOUCHER_POINTS == 0 else "Points used")
            else:
                title = {"pos.order": "In-store purchase", "sale.order": "Online order"}.get(
                    line.order_model or "", "Points added")
            ref = ""
            if line.order_model and line.order_id and line.order_model in request.env:
                order = request.env[line.order_model].sudo().browse(line.order_id).exists()
                ref = order.name if order and "name" in order._fields else ""
            when = line.create_date.replace(tzinfo=ZoneInfo("UTC")).astimezone(DAR_TZ)
            date_label = f"{when.day} {when:%b}"
            rows.append({
                "title": title,
                "subtitle": f"{ref} · {date_label}" if ref else date_label,
                "points": f"{'+' if net > 0 else '−'}{abs(net):,.0f} pts",
                "kind": "in" if net > 0 else "out",
                "icon": "shop" if net > 0 else "points",
            })
        return rows

    @staticmethod
    def _stephans_next_groom(appointment):
        if not appointment:
            return None
        local = fields.Datetime.to_datetime(appointment.appointment_date).replace(tzinfo=ZoneInfo("UTC")).astimezone(DAR_TZ)
        branch = dict(appointment._fields["branch"].selection).get(appointment.branch, "") if "branch" in appointment._fields else ""
        time_label = local.strftime("%I:%M %p").lstrip("0")
        parts = [f"{local:%a} {local.day} {local:%b}", time_label]
        if branch:
            parts.append(branch.split(" (")[0])
        return {
            "pet": appointment.pet_name or "your pet",
            "when": " · ".join(parts),
            "url": f"/my/grooming/{appointment.id}",
        }

    @route(["/my/wallet", "/my/wallet/page/<int:page>"], type="http", auth="user", website=True)
    def portal_my_sky_wallet(self, page=1, **_kw):
        wallet = request.env["pos.wallet"]._sky_wallet_for_partner(request.env.user.partner_id)
        WalletTx = request.env["pos.wallet.transaction"].sudo()
        domain = [("wallet_id", "=", wallet.id)] if wallet else [("id", "=", 0)]
        total = WalletTx.search_count(domain)
        pager = portal_pager(url="/my/wallet", total=total, page=page, step=self._items_per_page)
        transactions = WalletTx.search(domain, order="id desc", limit=self._items_per_page, offset=pager["offset"])

        values = self._prepare_portal_layout_values()
        values.update({
            "page_name": "sky_wallet",
            "wallet": wallet,
            "transactions": transactions,
            "pager": pager,
            "points_cards": self._sky_wallet_points_cards(),
            "support_whatsapp": "+255 769 324 445",
        })
        return request.render("stephans_wallet_rewards.portal_my_sky_wallet", values)
