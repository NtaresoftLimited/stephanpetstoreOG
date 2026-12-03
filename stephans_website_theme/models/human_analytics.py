# -*- coding: utf-8 -*-
"""JS-verified human website traffic, product views, searches, and CTA clicks.

Stealth/AI scrapers spoof standard Chrome User-Agents and hit HTML pages without
executing JavaScript or loading assets. This model stores lightweight events
fired exclusively by real JS-executing browsers via `/stephans/api/track`,
enriched server-side with Cloudflare's trusted `CF-IPCountry` header.
"""

from odoo import fields, models


class StephansHumanEvent(models.Model):
    _name = "stephans.human.event"
    _description = "Verified Human Website Event"
    _order = "create_date desc, id desc"

    event_type = fields.Selection(
        [
            ("pageview", "Pageview"),
            ("search", "Product Search"),
            ("click", "CTA Click"),
            ("view_category", "View Category"),
            ("view_content", "View Product"),
            ("add_to_cart", "Add to Cart"),
            ("initiate_checkout", "Initiate Checkout"),
            ("purchase", "Purchase"),
            ("complete_registration", "Complete Registration"),
            ("schedule", "Schedule Grooming"),
        ],
        required=True,
        default="pageview",
        index=True,
    )
    session_key = fields.Char(required=True, index=True)
    country_code = fields.Char(size=4, index=True)
    country_name = fields.Char(index=True)
    device_type = fields.Selection(
        [
            ("mobile", "Mobile"),
            ("desktop", "Desktop"),
        ],
        default="desktop",
        index=True,
    )
    path = fields.Char(index=True)
    page_title = fields.Char()
    product_id = fields.Many2one(
        "product.template",
        string="Product",
        ondelete="set null",
        index=True,
    )
    search_query = fields.Char(index=True)
    cta_target = fields.Char(index=True)
    cta_label = fields.Char()
    referrer_host = fields.Char(index=True)
    utm_source = fields.Char(index=True)
    utm_medium = fields.Char(index=True)
    utm_campaign = fields.Char(index=True)
    utm_content = fields.Char(index=True)
    utm_term = fields.Char(index=True)
    landing_path = fields.Char(index=True)
    pet_category = fields.Char(index=True)
    order_id = fields.Many2one("sale.order", ondelete="set null", index=True)
    is_internal_user = fields.Boolean(default=False, index=True)
