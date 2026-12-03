# -*- coding: utf-8 -*-
"""Christmas 2026 campaign configuration, product tagging, and Meta Pixel settings."""

from odoo import fields, models


class ProductTemplateChristmas(models.Model):
    _inherit = "product.template"

    xmas_campaign_eligible = fields.Boolean(
        string="Christmas 2026 Eligible",
        default=False,
        index=True,
        help="Include this product in the Christmas 2026 campaign landing pages.",
    )
    xmas_category = fields.Selection(
        [
            ("dogs", "Dogs"),
            ("cats", "Cats"),
            ("small-animals", "Small Animals"),
        ],
        string="Christmas Pet Category",
        index=True,
        help="Primary Christmas landing page category for this product.",
    )
    xmas_featured = fields.Boolean(
        string="Featured Christmas Offer (Top 3)",
        default=False,
        index=True,
        help="Display in the top 3 featured offers on the Christmas category page.",
    )
    xmas_featured_sequence = fields.Integer(
        string="Christmas Featured Sequence",
        default=10,
    )
    xmas_promo_price = fields.Float(
        string="Christmas Promo Price (TZS)",
        digits="Product Price",
        default=0.0,
        help="Optional promotional price shown alongside the original list price.",
    )
    xmas_campaign_dates = fields.Char(
        string="Christmas Offer Dates",
        default="1–24 Dec 2026",
    )
    xmas_meta_eligible = fields.Boolean(
        string="Meta Commerce Eligible",
        default=True,
        help="Uncheck for veterinary medicines or restricted items until Meta Commerce eligibility is confirmed.",
    )


class ResConfigSettingsChristmas(models.TransientModel):
    _inherit = "res.config.settings"

    stephans_meta_pixel_id = fields.Char(
        string="Meta Pixel ID",
        config_parameter="stephans.meta_pixel_id",
        help="Numeric Meta Pixel ID (e.g. 123456789012345). Leave blank to keep Meta Pixel disabled.",
    )
    stephans_xmas_dates = fields.Char(
        string="Christmas Campaign Dates",
        config_parameter="stephans.xmas_dates",
        default="1–24 December 2026",
    )
    stephans_xmas_ad_spend = fields.Float(
        string="Christmas Paid Ad Spend (TZS)",
        config_parameter="stephans.xmas_ad_spend",
        default=0.0,
        help="Total Meta ad spend in TZS used by LuCy to compute ROAS and Cost per Purchase.",
    )
