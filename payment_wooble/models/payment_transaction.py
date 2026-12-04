# -*- coding: utf-8 -*-

import logging
import re
from datetime import timedelta
from urllib.parse import quote

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import urls

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment_wooble import const

_logger = logging.getLogger(__name__)


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    wooble_channel = fields.Selection(
        [("mno", "Mobile Money"), ("card", "Card")],
        string="Wooble Channel",
        readonly=True,
        copy=False,
    )
    wooble_mno_provider = fields.Char(
        string="Wooble Mobile Network",
        readonly=True,
        copy=False,
    )
    wooble_receipt_id = fields.Char(
        string="Wooble Network Receipt ID",
        readonly=True,
        copy=False,
    )
    wooble_payer_phone = fields.Char(
        string="Wooble Payer Phone / Name",
        readonly=True,
        copy=False,
    )
    wooble_payment_url = fields.Char(
        string="Wooble Card Payment URL",
        readonly=True,
        copy=False,
    )

    # === REFERENCE GENERATION === #

    @api.model
    def _compute_reference(self, provider_code, prefix=None, separator="-", **kwargs):
        """Ensure Wooble transactionId is unique, <= 50 chars, [A-Za-z0-9_-] (Section 14.3)."""
        if provider_code == "wooble":
            if not prefix:
                prefix = self.sudo()._compute_reference_prefix(separator, **kwargs) or "SPS"
            prefix = re.sub(r"[^A-Za-z0-9_-]", "", str(prefix))[:28] or "SPS"
            prefix = payment_utils.singularize_reference_prefix(prefix=prefix, separator=separator)
            ref = super()._compute_reference(
                provider_code, prefix=prefix, separator=separator, **kwargs
            )
            return re.sub(r"[^A-Za-z0-9_-]", "", ref)[:50]
        return super()._compute_reference(
            provider_code, prefix=prefix, separator=separator, **kwargs
        )

    # === PHONE NORMALIZATION === #

    @staticmethod
    def _wooble_normalize_phone(raw_phone):
        """Normalize Tanzanian phone number to 12-digit 255XXXXXXXXX format (Section 14.2)."""
        digits = re.sub(r"\D", "", str(raw_phone or ""))
        if digits.startswith("00255"):
            digits = digits[2:]
        if digits.startswith("255") and len(digits) == 12:
            return digits
        if digits.startswith("0") and len(digits) == 10:
            return "255" + digits[1:]
        if len(digits) == 9 and digits[0] in ("6", "7"):
            return "255" + digits
        return digits

    # === CHECKOUT RENDERING === #

    def _get_specific_rendering_values(self, processing_values):
        res = super()._get_specific_rendering_values(processing_values)
        if self.provider_code != "wooble":
            return res

        pm_code = self.payment_method_code
        base_url = self.provider_id.get_base_url()

        if pm_code in const.MNO_PROVIDER_MAP:
            return self._wooble_initiate_mno_collection(pm_code, base_url)
        if pm_code == "wooble_card":
            return self._wooble_initiate_card_checkout(base_url)

        self._set_error(_("Unsupported Wooble payment method: %s", pm_code))
        return {}

    def _wooble_initiate_mno_collection(self, pm_code, base_url):
        """Submit Mobile Money USSD push collection (Section 6)."""
        self.ensure_one()
        mno_provider = const.MNO_PROVIDER_MAP[pm_code]
        mno_label = const.MNO_LABELS.get(pm_code, mno_provider)

        if self.currency_id.name != "TZS":
            self._set_error(_("Mobile Money payments only support TZS currency."))
            return {}

        amount_tzs = int(round(self.amount))
        if amount_tzs <= 0 or amount_tzs > const.MNO_MAX_AMOUNT_TZS:
            self._set_error(
                _("Mobile Money amount must be between TZS 1 and TZS %s.", f"{const.MNO_MAX_AMOUNT_TZS:,}")
            )
            return {}

        phone = self._wooble_normalize_phone(self.partner_phone)
        if not (phone.startswith("255") and len(phone) == 12):
            self._set_error(
                _("Please enter a valid Tanzanian mobile number (e.g. 07XX XXX XXX or +255 7XX XXX XXX) in your checkout details.")
            )
            return {}

        payload = {
            "transactionId": self.reference,
            "phoneNumber": phone,
            "amount": amount_tzs,
            "provider": mno_provider,
        }
        try:
            body = self.provider_id._wooble_make_request(
                "collection", "POST", "/api/client/mno/checkout", payload=payload
            )
        except ValidationError as err:
            self._set_error(str(err))
            return {}

        data = body.get("data")
        wooble_internal_id = False
        if isinstance(data, dict):
            if data.get("isSuccess") is False:
                self._set_error(data.get("message") or _("Wooble rejected the collection request."))
                return {}
            wooble_internal_id = data.get("data") or False

        self.sudo().with_context(payment_safe_write=True).write({
            "wooble_channel": "mno",
            "wooble_mno_provider": mno_provider,
            "wooble_payer_phone": phone,
            "provider_reference": wooble_internal_id or self.provider_reference,
        })
        self._set_pending(
            state_message=_(
                "USSD prompt sent via %(network)s to %(phone)s. Please enter your PIN on your phone to complete payment.",
                network=mno_label,
                phone=phone,
            )
        )
        status_url = urls.urljoin(
            base_url, f"/payment/wooble/mno/status?reference={quote(self.reference)}"
        )
        return {"api_url": status_url, "http_method": "get"}

    def _wooble_initiate_card_checkout(self, base_url):
        """Create hosted Visa/Mastercard checkout session (Section 16.1)."""
        self.ensure_one()
        first_name, last_name = payment_utils.split_partner_name(self.partner_name or "Customer")
        first_name = (first_name or "Customer")[:100]
        last_name = (last_name or first_name)[:100]

        currency_code = self.currency_id.name
        amount = int(round(self.amount)) if currency_code == "TZS" else round(float(self.amount), 2)
        phone = self._wooble_normalize_phone(self.partner_phone) or "255700000000"

        redirect_url = urls.urljoin(
            base_url, f"/payment/wooble/card/return?reference={quote(self.reference)}"
        )
        cancel_url = urls.urljoin(
            base_url, f"/payment/wooble/card/cancel?reference={quote(self.reference)}"
        )

        payload = {
            "transactionId": self.reference,
            "amount": amount,
            "currency": currency_code,
            "customer": {
                "firstName": first_name,
                "lastName": last_name,
                "email": self.partner_email or "orders@stephanspetstore.co.tz",
                "phone": phone,
                "address": (self.partner_address or "Dar es Salaam")[:180],
                "city": (self.partner_city or "Dar es Salaam")[:100],
                "state": (self.partner_state_id.name if self.partner_state_id else "Dar es Salaam")[:100],
                "postcode": (self.partner_zip or "11101")[:20],
                "country": (self.partner_country_id.code if self.partner_country_id else "TZ"),
            },
            "redirectUrl": redirect_url,
            "cancelUrl": cancel_url,
        }
        try:
            body = self.provider_id._wooble_make_request(
                "card", "POST", "/api/client/card/checkout", payload=payload
            )
        except ValidationError as err:
            self._set_error(str(err))
            return {}

        data = body.get("data") or {}
        payment_url = data.get("paymentUrl")
        if not payment_url:
            self._set_error(_("Wooble did not return a card checkout URL."))
            return {}

        self.sudo().with_context(payment_safe_write=True).write({
            "wooble_channel": "card",
            "provider_reference": data.get("reference") or self.provider_reference,
            "wooble_payment_url": payment_url,
        })
        self._set_pending(state_message=_("Redirected to Wooble secure card checkout."))
        return {"api_url": payment_url, "http_method": "get"}

    # === NOTIFICATION & STATUS PROCESSING === #

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        if provider_code != "wooble":
            return super()._extract_reference(provider_code, payment_data)
        return (
            payment_data.get("transactionId")
            or payment_data.get("trxId")
            or payment_data.get("reference")
        )

    def _extract_amount_data(self, payment_data):
        """Extract amount/currency when present (e.g. Card Inquiry); skip when omitted (MNO callbacks)."""
        if self.provider_code != "wooble":
            return super()._extract_amount_data(payment_data)
        amount = payment_data.get("amount")
        currency_code = payment_data.get("currency")
        if amount is not None and currency_code:
            return {"amount": float(amount), "currency_code": str(currency_code).upper()}
        return None

    def _apply_updates(self, payment_data):
        if self.provider_code != "wooble":
            return super()._apply_updates(payment_data)

        raw_status = payment_data.get("status")
        # Section 11.2: "success": false and "status": null -> treat as FAILED
        if raw_status is None:
            if payment_data.get("success") is False or payment_data.get("isSuccess") is False:
                status = "FAILED"
            else:
                status = "PENDING"
        else:
            status = str(raw_status).strip().upper()

        # Section 11.3: Never move backwards once SUCCESS / done
        if self.state == "done" and status not in const.PAYMENT_STATUS_MAPPING["done"]:
            _logger.warning(
                "Ignoring non-success Wooble update (%s) for already-done tx %s",
                status, self.reference,
            )
            return

        updates = {}
        prov_tx_id = payment_data.get("providerTransactionId")
        if prov_tx_id:
            updates["provider_reference"] = prov_tx_id
        receipt_id = payment_data.get("providerReceiptId")
        if receipt_id:
            updates["wooble_receipt_id"] = receipt_id
        payer = payment_data.get("paymentDoneBy")
        if payer:
            updates["wooble_payer_phone"] = payer
        if updates:
            self.sudo().with_context(payment_safe_write=True).write(updates)

        msg = payment_data.get("message") or ""

        if status in const.PAYMENT_STATUS_MAPPING["done"]:
            self._set_done(state_message=msg or _("Payment confirmed by Wooble."))
        elif status in const.PAYMENT_STATUS_MAPPING["pending"]:
            self._set_pending(state_message=msg or _("Payment is pending confirmation."))
        elif status in const.PAYMENT_STATUS_MAPPING["cancel"]:
            self._set_canceled(state_message=msg or _("Payment expired or cancelled."))
        elif status in const.PAYMENT_STATUS_MAPPING["error"]:
            self._set_error(msg or _("Payment failed (%s).", status))
        else:
            _logger.warning("Unknown Wooble status '%s' for tx %s", status, self.reference)

    # === INQUIRY & SCHEDULED RECONCILIATION (Section 8 & 16.4) === #

    def _wooble_inquire(self):
        """Poll Wooble Inquiry API for this transaction and update state."""
        self.ensure_one()
        if self.provider_code != "wooble" or self.state == "done":
            return False

        is_card = self.wooble_channel == "card" or self.payment_method_code == "wooble_card"
        product_type = "card" if is_card else "collection"
        endpoint = (
            f"/api/client/card/inquire/{quote(self.reference)}"
            if is_card
            else f"/api/client/mno/inquire/{quote(self.reference)}"
        )
        try:
            body = self.provider_id._wooble_make_request(product_type, "GET", endpoint)
        except ValidationError as err:
            _logger.info("Wooble inquiry for %s returned error: %s", self.reference, err)
            return False

        data = body.get("data")
        if isinstance(data, dict):
            # Ensure reference is always present for _record
            if not data.get("transactionId"):
                data["transactionId"] = self.reference
            self.sudo()._record(data)
            return True
        return False

    @api.model
    def _cron_wooble_reconcile_pending(self):
        """Reconcile pending Wooble transactions older than 2 minutes (Section 8.2 & 15)."""
        now = fields.Datetime.now()
        min_age = now - timedelta(minutes=2)
        max_age = now - timedelta(hours=24)
        pending_txs = self.sudo().search([
            ("provider_code", "=", "wooble"),
            ("state", "=", "pending"),
            ("create_date", "<=", min_age),
            ("create_date", ">=", max_age),
        ], limit=50)
        for tx in pending_txs:
            try:
                tx._wooble_inquire()
            except Exception as err:
                _logger.warning("Wooble reconciliation failed for %s: %s", tx.reference, err)
