# -*- coding: utf-8 -*-
"""Permanent redirects for high-value product URLs retained in Google Search."""

from odoo import http
from odoo.http import request


LEGACY_PRODUCT_REDIRECTS = {
    "/shop/balang-square-dog-bed-1112": "/shop/item-419-balang-square-dog-bed-1843",
    "/shop/bravecto-10-20kg-844": "/shop/item-151-bravecto-10-20kg-1696",
    "/products/bravecto-10-20kg-844": "/shop/item-151-bravecto-10-20kg-1696",
    "/shop/bioline-tofu-cat-litter-6l-1465": "/shop/item-726-bioline-tofu-with-bentonite-cat-litter-6l-1973",
    "/shop/summit-10-pate-delish-with-chicken-85g-2516": "/shop/s-item0896-summit-10-grain-free-adult-cat-paté-delish-with-chicken-85g-2094",
    "/shop/summit-10-pate-delish-with-beef-85g-2520": "/shop/s-item0904-summit-10-grain-free-adult-cat-paté-delish-with-beef-85g-2098",
    "/shop/poop-bags-947": "/shop/item-254-poop-bags-1752",
}


class StephansLegacyProductRedirects(http.Controller):

    @http.route(
        list(LEGACY_PRODUCT_REDIRECTS),
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET"],
    )
    def legacy_product_redirect(self, **kwargs):
        target = LEGACY_PRODUCT_REDIRECTS.get(request.httprequest.path)
        if not target:
            return request.not_found()
        return request.redirect(target, code=301, local=True)
