# -*- coding: utf-8 -*-

import logging
import time

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from odoo.addons.payment_wooble import const

_logger = logging.getLogger(__name__)

# Per-worker in-memory token cache: key -> (token, expires_at_monotonic)
_TOKEN_CACHE = {}


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    code = fields.Selection(
        selection_add=[("wooble", "Wooble")],
        ondelete={"wooble": "set default"},
    )
    wooble_collection_api_key = fields.Char(
        string="Collection API Key (Mobile Money)",
        help="API key from Wooble Merchant Portal for the Collection (M-Pesa / Tigo / Airtel) product.",
        copy=False,
    )
    wooble_collection_api_secret = fields.Char(
        string="Collection API Secret (Mobile Money)",
        help="64-character API secret for the Collection product (stored server-side only).",
        copy=False,
        groups="base.group_system",
    )
    wooble_card_api_key = fields.Char(
        string="Card API Key (Visa / Mastercard)",
        help="Optional separate API key from Wooble for the Card Payments product.",
        copy=False,
    )
    wooble_card_api_secret = fields.Char(
        string="Card API Secret (Visa / Mastercard)",
        help="64-character API secret for the Card Payments product.",
        copy=False,
        groups="base.group_system",
    )
    wooble_sandbox_url = fields.Char(
        string="Wooble Sandbox Base URL",
        default=const.SANDBOX_BASE_URL,
        help="Sandbox API base URL used when provider state is Test Mode.",
    )

    # === COMPUTE / CONFIG HELPERS === #

    def _get_supported_currencies(self):
        supported_currencies = super()._get_supported_currencies()
        if self.code == "wooble":
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name in const.SUPPORTED_CURRENCIES
            )
        return supported_currencies

    def _get_default_payment_method_codes(self):
        self.ensure_one()
        if self.code != "wooble":
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _wooble_get_base_url(self):
        self.ensure_one()
        if self.is_live:
            return const.LIVE_BASE_URL
        return (self.wooble_sandbox_url or const.SANDBOX_BASE_URL).rstrip("/")

    def _wooble_get_credentials(self, product_type):
        self.ensure_one()
        provider_sudo = self.sudo()
        if product_type == "card":
            key = (provider_sudo.wooble_card_api_key or "").strip()
            secret = (provider_sudo.wooble_card_api_secret or "").strip()
            if not key or not secret:
                raise ValidationError(
                    _("Wooble Card Payments credentials are not configured yet.")
                )
            return key, secret
        key = (provider_sudo.wooble_collection_api_key or "").strip()
        secret = (provider_sudo.wooble_collection_api_secret or "").strip()
        if not key or not secret:
            raise ValidationError(
                _("Wooble Mobile Money (Collection) credentials are not configured yet.")
            )
        return key, secret

    def _wooble_get_access_token(self, product_type="collection", force_refresh=False):
        """Generate or reuse cached Bearer access token (Section 4.1 & 4.3)."""
        self.ensure_one()
        api_key, api_secret = self._wooble_get_credentials(product_type)
        cache_key = (self.id, bool(self.is_live), product_type, api_key)

        if not force_refresh and cache_key in _TOKEN_CACHE:
            token, expires_at = _TOKEN_CACHE[cache_key]
            if time.monotonic() < expires_at:
                return token

        url = f"{self._wooble_get_base_url()}/api/client/auth/generate-token"
        try:
            resp = requests.post(
                url,
                json={"apiKey": api_key, "apiSecret": api_secret},
                headers={"Content-Type": "application/json"},
                timeout=const.REQUEST_TIMEOUT,
            )
        except requests.RequestException as err:
            _logger.exception("Wooble token request failed (%s): %s", product_type, err)
            raise ValidationError(
                _("Could not reach Wooble payment gateway. Please try again.")
            ) from err

        try:
            body = resp.json()
        except ValueError:
            body = {}

        if resp.status_code != 200 or not body.get("success"):
            msg = body.get("message") or f"HTTP {resp.status_code}"
            _logger.warning(
                "Wooble token error (%s, is_live=%s): %s", product_type, self.is_live, msg
            )
            raise ValidationError(
                _("Wooble authentication failed: %s", msg)
            )

        data = body.get("data") or {}
        token = data.get("token")
        expires_in = int(data.get("expires_in") or 900)
        if not token:
            raise ValidationError(_("Wooble returned an empty access token."))

        # Renew 60 seconds before expiry per Section 4.3
        _TOKEN_CACHE[cache_key] = (token, time.monotonic() + max(expires_in - 60, 30))
        return token

    def _wooble_make_request(self, product_type, method, endpoint, payload=None):
        """Send an authenticated request to Wooble with automatic 401 token retry."""
        self.ensure_one()
        url = f"{self._wooble_get_base_url()}{endpoint}"

        for attempt in range(2):
            token = self._wooble_get_access_token(
                product_type=product_type, force_refresh=(attempt == 1)
            )
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }
            try:
                resp = requests.request(
                    method=method.upper(),
                    url=url,
                    json=payload if method.upper() != "GET" else None,
                    headers=headers,
                    timeout=const.REQUEST_TIMEOUT,
                )
            except requests.RequestException as err:
                _logger.exception("Wooble API request failed %s %s: %s", method, endpoint, err)
                raise ValidationError(
                    _("Connection error communicating with Wooble. Please try again.")
                ) from err

            try:
                body = resp.json()
            except ValueError:
                body = {"success": False, "code": resp.status_code, "message": resp.text[:200]}

            # Section 4.3: retry once on 401 TOKEN_EXPIRED / TOKEN_INVALID / TOKEN_REVOKED
            if resp.status_code == 401 and attempt == 0:
                _logger.info("Wooble returned 401 on %s, refreshing token and retrying once.", endpoint)
                continue

            if resp.status_code == 403:
                raise ValidationError(
                    _("Wooble rejected this server IP (403 IP_NOT_ALLOWED). Please whitelist server IP with PayGuard.")
                )

            if resp.status_code != 200 or not body.get("success"):
                msg = body.get("message") or f"HTTP {resp.status_code}"
                detail = body.get("data")
                if isinstance(detail, dict) and detail:
                    detail_txt = "; ".join(f"{k}: {v}" for k, v in detail.items())
                    msg = f"{msg} ({detail_txt})"
                _logger.warning(
                    "Wooble API error %s %s -> HTTP %s: %s",
                    method, endpoint, resp.status_code, msg,
                )
                raise ValidationError(_("Wooble payment error: %s", msg))

            return body

        raise ValidationError(_("Wooble authentication failed after token refresh."))

    # === ADMIN ACTION === #

    def action_wooble_test_connection(self):
        """Verify Wooble credentials and fetch wallet balances from the provider form."""
        self.ensure_one()
        if self.code != "wooble":
            return False

        messages = []
        env_label = "LIVE" if self.is_live else "SANDBOX"

        if self.sudo().wooble_collection_api_key and self.sudo().wooble_collection_api_secret:
            try:
                res = self._wooble_make_request("collection", "GET", "/api/client/mno/balance")
                data = res.get("data") or {}
                messages.append(
                    f"Mobile Money ({env_label}) OK — Collections: TZS {data.get('collections', 0):,.0f}, "
                    f"Disbursements: TZS {data.get('disbursements', 0):,.0f}"
                )
            except ValidationError as err:
                messages.append(f"Mobile Money ({env_label}) FAILED — {err}")
        else:
            messages.append("Mobile Money: not configured yet.")

        if self.sudo().wooble_card_api_key and self.sudo().wooble_card_api_secret:
            try:
                res = self._wooble_make_request("card", "GET", "/api/client/card/balance")
                data = res.get("data") or []
                summary = ", ".join(
                    f"{row.get('currency', 'TZS')} avail {row.get('availableBalance', 0):,.0f}"
                    for row in data
                ) or "Connected"
                messages.append(f"Card Payments ({env_label}) OK — {summary}")
            except ValidationError as err:
                messages.append(f"Card Payments ({env_label}) FAILED — {err}")
        else:
            messages.append("Card Payments: not configured yet.")

        raise UserError("\n".join(messages))
