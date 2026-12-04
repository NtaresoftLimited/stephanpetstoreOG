# -*- coding: utf-8 -*-
"""First/last-touch social attribution, funnel timestamps, and gross profit on website sale orders."""

from odoo import api, fields, models


ATTRIBUTION_KEYS = ("source", "medium", "campaign", "content", "term", "landing_path")


def infer_pet_category(landing_path=None, content=None):
    text = f"{landing_path or ''} {content or ''}".lower()
    if "small-animal" in text or "small_animal" in text:
        return "small-animals"
    if "cat" in text:
        return "cats"
    if "dog" in text:
        return "dogs"
    return False


class SaleOrderAttribution(models.Model):
    _inherit = "sale.order"

    first_utm_source = fields.Char(index=True, copy=False)
    first_utm_medium = fields.Char(index=True, copy=False)
    first_utm_campaign = fields.Char(index=True, copy=False)
    first_utm_content = fields.Char(index=True, copy=False)
    first_utm_term = fields.Char(index=True, copy=False)
    first_landing_path = fields.Char(index=True, copy=False)
    last_utm_source = fields.Char(index=True, copy=False)
    last_utm_medium = fields.Char(index=True, copy=False)
    last_utm_campaign = fields.Char(index=True, copy=False)
    last_utm_content = fields.Char(index=True, copy=False)
    last_utm_term = fields.Char(index=True, copy=False)
    last_landing_path = fields.Char(index=True, copy=False)

    campaign_pet_category = fields.Char(index=True, copy=False)
    campaign_whatsapp_clicked = fields.Boolean(default=False, copy=False)
    campaign_cart_dt = fields.Datetime(copy=False)
    campaign_checkout_dt = fields.Datetime(copy=False)
    campaign_gross_profit = fields.Float(
        string="Campaign Gross Profit",
        compute="_compute_campaign_metrics",
        digits="Product Price",
    )
    campaign_fulfilment_channel = fields.Selection(
        [
            ("masaki_collection", "Masaki Collection"),
            ("mikocheni_collection", "Mikocheni Collection"),
            ("delivery", "Delivery"),
        ],
        compute="_compute_campaign_metrics",
        string="Fulfilment Channel",
    )

    @api.depends(
        "amount_untaxed",
        "order_line.product_id.standard_price",
        "order_line.product_uom_qty",
        "order_line.is_delivery",
        "carrier_id.name",
    )
    def _compute_campaign_metrics(self):
        for order in self:
            cogs = 0.0
            for line in order.order_line:
                if getattr(line, "is_delivery", False) or not line.product_id:
                    continue
                cogs += float(line.product_id.standard_price or 0.0) * float(line.product_uom_qty or 0.0)
            order.campaign_gross_profit = float(order.amount_untaxed or 0.0) - cogs

            carrier_name = (order.carrier_id.name or "").lower() if getattr(order, "carrier_id", False) else ""
            if "masaki" in carrier_name:
                order.campaign_fulfilment_channel = "masaki_collection"
            elif "mikocheni" in carrier_name:
                order.campaign_fulfilment_channel = "mikocheni_collection"
            else:
                order.campaign_fulfilment_channel = "delivery"

    @api.model_create_multi
    def create(self, vals_list):
        try:
            from odoo.http import request

            first = request.session.get("stephans_utm_first", {}) if request else {}
            last = request.session.get("stephans_utm_last", {}) if request else {}
            wa_clicked = bool(request.session.get("stephans_whatsapp_clicked")) if request else False
        except Exception:
            first, last, wa_clicked = {}, {}, False

        now = fields.Datetime.now()
        for vals in vals_list:
            if vals.get("website_id"):
                vals.setdefault("campaign_cart_dt", now)
                if wa_clicked:
                    vals.setdefault("campaign_whatsapp_clicked", True)
                for key in ATTRIBUTION_KEYS:
                    field_key = "landing_path" if key == "landing_path" else f"utm_{key}"
                    if first.get(key):
                        vals.setdefault(f"first_{field_key}", first[key])
                    if last.get(key):
                        vals.setdefault(f"last_{field_key}", last[key])
                pet_cat = infer_pet_category(
                    last.get("landing_path") or first.get("landing_path"),
                    last.get("content") or first.get("content"),
                )
                if pet_cat:
                    vals.setdefault("campaign_pet_category", pet_cat)
        return super().create(vals_list)

    def apply_session_attribution(self, first=None, last=None, whatsapp_clicked=False, checkout_started=False):
        """Fill first touch once, refresh last touch, and record funnel flags on active website carts."""
        first, last = first or {}, last or {}
        now = fields.Datetime.now()
        for order in self.filtered(lambda o: bool(o.website_id) and o.state in ("draft", "sent")):
            vals = {}
            if not order.campaign_cart_dt:
                vals["campaign_cart_dt"] = now
            if checkout_started and not order.campaign_checkout_dt:
                vals["campaign_checkout_dt"] = now
            if whatsapp_clicked and not order.campaign_whatsapp_clicked:
                vals["campaign_whatsapp_clicked"] = True
            for key in ATTRIBUTION_KEYS:
                field_key = "landing_path" if key == "landing_path" else f"utm_{key}"
                first_field = f"first_{field_key}"
                last_field = f"last_{field_key}"
                if first.get(key) and not order[first_field]:
                    vals[first_field] = first[key]
                if last.get(key):
                    vals[last_field] = last[key]
            pet_cat = infer_pet_category(
                last.get("landing_path") or first.get("landing_path"),
                last.get("content") or first.get("content"),
            )
            if pet_cat and not order.campaign_pet_category:
                vals["campaign_pet_category"] = pet_cat
            if vals:
                order.sudo().write(vals)
