# -*- coding: utf-8 -*-
"""Tanzania-first defaults and phone normalization for the website checkout."""

import re

from odoo.http import request

from odoo.addons.website_sale.controllers.main import WebsiteSale


class StephansWebsiteSaleTZ(WebsiteSale):

    @staticmethod
    def _normalise_tz_phone(phone):
        """Normalize Tanzanian phone inputs to E.164 (+255XXXXXXXXX).

        Leaves already-valid international numbers intact so foreign customers are never blocked.
        """
        raw = str(phone or "").strip()
        if not raw:
            return raw
        compact = re.sub(r"[\s()\-]", "", raw)
        digits = re.sub(r"\D", "", compact)
        if not digits:
            return raw
        if digits.startswith("00") and len(digits) > 8:
            digits = digits[2:]
        if len(digits) == 10 and digits.startswith("0") and digits[1] in ("6", "7"):
            return "+255" + digits[1:]
        if len(digits) == 9 and digits[0] in ("6", "7"):
            return "+255" + digits
        if digits.startswith("255") and len(digits) == 12:
            return "+" + digits
        return raw

    def _get_default_country(self, order_sudo=False, **kwargs):
        """New checkout addresses start on Tanzania instead of the visitor's GeoIP country.

        Matches the Odoo 19/20 signature (website_sale overrides portal's hook). Only used when the
        customer has no country yet; customers can still pick another country.
        """
        tanzania = request.env.ref("base.tz", raise_if_not_found=False)
        if tanzania:
            return tanzania.sudo()
        return super()._get_default_country(order_sudo=order_sudo, **kwargs)

    def _parse_form_data(self, form_data):
        """Normalize Tanzanian phone numbers to +255... on checkout address submission."""
        address_values, extra_form_data = super()._parse_form_data(form_data)
        if address_values.get("phone"):
            address_values["phone"] = self._normalise_tz_phone(address_values["phone"])
        return address_values, extra_form_data

    def _stamp_checkout_attribution(self):
        try:
            order_id = request.session.get("sale_order_id")
            if order_id:
                order = request.env["sale.order"].sudo().browse(order_id).exists()
                if order:
                    order.apply_session_attribution(
                        first=request.session.get("stephans_utm_first") or {},
                        last=request.session.get("stephans_utm_last") or {},
                        whatsapp_clicked=bool(request.session.get("stephans_whatsapp_clicked")),
                        checkout_started=True,
                    )
        except Exception:
            pass

    def shop_checkout(self, **post):
        self._stamp_checkout_attribution()
        return super().shop_checkout(**post)

    def shop_payment(self, **post):
        self._stamp_checkout_attribution()
        return super().shop_payment(**post)
