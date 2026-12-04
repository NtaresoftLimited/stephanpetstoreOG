# -*- coding: utf-8 -*-
"""Populate website.visitor.country_id from Cloudflare's CF-IPCountry header.

Odoo 20 creates and updates website visitors via raw SQL in `_upsert_visitor()`
(bypassing `create()`). We hook `_upsert_visitor()` to pass Cloudflare's
`CF-IPCountry` when GeoIP didn't provide a country code, and to backfill
`country_id` on returning visitors whose `country_id` is still NULL.
"""

import logging

from odoo import api, models
from odoo.http import request

_logger = logging.getLogger(__name__)


class WebsiteVisitorCloudflare(models.Model):
    _inherit = "website.visitor"

    @staticmethod
    def _get_cf_country_code():
        try:
            headers = request.httprequest.headers if request else None
            cc = (headers.get("CF-IPCountry") or "").strip().upper() if headers else ""
            if cc and len(cc) == 2 and cc.isalpha() and cc not in ("XX", "T1"):
                return cc
        except Exception as err:
            _logger.warning("Failed reading CF-IPCountry header: %s", err)
        return None

    def _upsert_visitor(
        self,
        token_or_partner_id,
        website_id,
        lang_id=None,
        country_code=None,
        timezone=None,
        url=None,
        **kwargs,
    ):
        if not country_code:
            country_code = self._get_cf_country_code()

        visitor_id, upsert_res = super()._upsert_visitor(
            token_or_partner_id,
            website_id,
            lang_id=lang_id,
            country_code=country_code,
            timezone=timezone,
            url=url,
            **kwargs,
        )

        # Backfill returning visitors created before Cloudflare country tracking was enabled
        if visitor_id and country_code and upsert_res == "updated":
            try:
                self.env.cr.execute(
                    """
                    UPDATE website_visitor
                       SET country_id = (SELECT id FROM res_country WHERE code = %s LIMIT 1)
                     WHERE id = %s
                       AND country_id IS NULL
                    """,
                    (country_code, visitor_id),
                )
            except Exception as err:
                _logger.warning("Failed backfilling country_id for visitor %s (%s): %s", visitor_id, country_code, err)

        return visitor_id, upsert_res

    @api.model_create_multi
    def create(self, vals_list):
        cc = self._get_cf_country_code()
        if cc:
            country = self.env["res.country"].sudo().search([("code", "=", cc)], limit=1)
            if country:
                for vals in vals_list:
                    if not vals.get("country_id"):
                        vals["country_id"] = country.id
        return super().create(vals_list)
