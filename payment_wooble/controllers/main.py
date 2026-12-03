# -*- coding: utf-8 -*-

import json
import logging
import time
from datetime import timedelta

from odoo import fields, http
from odoo.http import request

from odoo.addons.payment_wooble import const

_logger = logging.getLogger(__name__)

# Throttle live Inquiry calls per tx reference (max 1 inquiry per 60s per Section 8.2)
_LAST_INQUIRY_TS = {}


class WoobleController(http.Controller):
    _mno_callback_url = "/payment/wooble/callback/mno"
    _card_callback_url = "/payment/wooble/callback/card"
    _mno_status_url = "/payment/wooble/mno/status"
    _mno_poll_url = "/payment/wooble/mno/poll"
    _card_return_url = "/payment/wooble/card/return"
    _card_cancel_url = "/payment/wooble/card/cancel"

    # === WEBHOOKS (Section 11 & Section 16.3) === #

    @http.route(
        [_mno_callback_url, _card_callback_url],
        type="http",
        auth="public",
        methods=["POST"],
        csrf=False,
        sitemap=False,
    )
    def wooble_callback(self, **kwargs):
        """Receive real-time Mobile Money or Card result callback from Wooble.

        Always responds quickly with HTTP 200 JSON (Section 11.3) and processes
        idempotently via `tx_sudo._record(data)`.
        """
        try:
            raw = request.httprequest.get_data(as_text=True) or "{}"
            data = json.loads(raw)
        except Exception:
            _logger.warning("Wooble callback received invalid JSON")
            return request.make_json_response({"received": False, "error": "invalid_json"}, status=400)

        if not isinstance(data, dict):
            return request.make_json_response({"received": False, "error": "invalid_payload"}, status=400)

        ref = data.get("transactionId") or data.get("reference") or data.get("trxId")
        _logger.info(
            "Wooble callback received for ref=%s status=%s success=%s receipt=%s",
            ref, data.get("status"), data.get("success", data.get("isSuccess")), data.get("providerReceiptId"),
        )

        if ref:
            tx_sudo = (
                request.env["payment.transaction"]
                .sudo()
                ._search_by_reference("wooble", data)
            )
            if tx_sudo:
                try:
                    tx_sudo._record(data)
                except Exception as err:
                    _logger.exception("Error processing Wooble callback for %s: %s", ref, err)
            else:
                _logger.warning("Wooble callback: no matching transaction for ref=%s", ref)

        return request.make_json_response({"received": True, "status": "ok"}, status=200)

    # === MOBILE MONEY USSD WAITING PAGE & POLLING === #

    @http.route(
        _mno_status_url,
        type="http",
        auth="public",
        website=True,
        methods=["GET"],
        sitemap=False,
    )
    def wooble_mno_status_page(self, reference=None, **kwargs):
        if not reference:
            return request.redirect("/payment/status")

        tx_sudo = (
            request.env["payment.transaction"]
            .sudo()
            .search([("provider_code", "=", "wooble"), ("reference", "=", reference)], limit=1)
        )
        if not tx_sudo:
            return request.redirect("/payment/status")

        if tx_sudo.state in ("done", "cancel", "error"):
            return request.redirect("/payment/status")

        network_label = const.MNO_LABELS.get(tx_sudo.payment_method_code, tx_sudo.wooble_mno_provider or "Mobile Money")
        return request.render(
            "payment_wooble.mno_status_page",
            {
                "tx": tx_sudo,
                "reference": tx_sudo.reference,
                "network_label": network_label,
                "phone": tx_sudo.wooble_payer_phone or tx_sudo.partner_phone or "",
                "amount_formatted": f"TZS {int(round(tx_sudo.amount)):,}",
                "poll_url": self._mno_poll_url,
            },
        )

    @http.route(
        _mno_poll_url,
        type="http",
        auth="public",
        methods=["GET"],
        csrf=False,
        sitemap=False,
    )
    def wooble_mno_poll(self, reference=None, **kwargs):
        if not reference:
            return request.make_json_response({"state": "error", "redirect": "/payment/status"})

        tx_sudo = (
            request.env["payment.transaction"]
            .sudo()
            .search([("provider_code", "=", "wooble"), ("reference", "=", reference)], limit=1)
        )
        if not tx_sudo:
            return request.make_json_response({"state": "error", "redirect": "/payment/status"})

        # In Sandbox mode, callbacks are never sent (Section 2.1), so allow immediate inquiry.
        # In Live mode, respect Section 8.2: wait >= 2 minutes and poll Inquiry at most once/minute.
        if tx_sudo.state == "pending":
            now_mono = time.monotonic()
            last_ts = _LAST_INQUIRY_TS.get(tx_sudo.reference, 0.0)
            is_sandbox = not tx_sudo.provider_id.is_live
            min_wait = timedelta(seconds=5) if is_sandbox else timedelta(minutes=2)
            age_ok = bool(tx_sudo.create_date and (fields.Datetime.now() - tx_sudo.create_date) >= min_wait)
            throttle_ok = (now_mono - last_ts) >= (10.0 if is_sandbox else 60.0)
            if age_ok and throttle_ok:
                _LAST_INQUIRY_TS[tx_sudo.reference] = now_mono
                tx_sudo._wooble_inquire()
                if len(_LAST_INQUIRY_TS) > 2000:
                    _LAST_INQUIRY_TS.clear()

        done_or_final = tx_sudo.state in ("done", "cancel", "error")
        return request.make_json_response({
            "state": tx_sudo.state,
            "message": tx_sudo.state_message or "",
            "redirect": "/payment/status" if done_or_final else "",
        })

    # === CARD RETURN & CANCEL (Section 16.2) === #

    @http.route(
        _card_return_url,
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
    )
    def wooble_card_return(self, reference=None, **kwargs):
        """Verify Card payment server-side via Inquiry API before redirecting (Section 16.2)."""
        if reference:
            tx_sudo = (
                request.env["payment.transaction"]
                .sudo()
                .search([("provider_code", "=", "wooble"), ("reference", "=", reference)], limit=1)
            )
            if tx_sudo and tx_sudo.state != "done":
                tx_sudo._wooble_inquire()
        return request.redirect("/payment/status")

    @http.route(
        _card_cancel_url,
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
    )
    def wooble_card_cancel(self, reference=None, **kwargs):
        if reference:
            tx_sudo = (
                request.env["payment.transaction"]
                .sudo()
                .search([("provider_code", "=", "wooble"), ("reference", "=", reference)], limit=1)
            )
            if tx_sudo and tx_sudo.state not in ("done", "cancel", "error"):
                # Double-check with Inquiry first; if still pending, mark canceled
                tx_sudo._wooble_inquire()
                if tx_sudo.state == "pending":
                    tx_sudo._set_canceled(state_message="Card payment was cancelled by customer.")
        return request.redirect("/payment/status")
