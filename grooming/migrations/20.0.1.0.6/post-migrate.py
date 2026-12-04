# -*- coding: utf-8 -*-
"""Update Dog Signature (super_premium) medium and large breed prices to 90,000 and 100,000
and remove duplicate grooming.price rows for the same (service_id, species, size_category)."""

import logging
from collections import defaultdict
from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    updates = {
        "grooming.price_super_dog_medium": 90000.0,
        "grooming.price_super_dog_large": 100000.0,
    }
    for xmlid, price in updates.items():
        record = env.ref(xmlid, raise_if_not_found=False)
        if record and record.price == 80000.0:
            record.price = price

    # Remove duplicate grooming.price rows, keeping XML-ID backed records first.
    xmlid_res_ids = set(
        env["ir.model.data"]
        .search([("model", "=", "grooming.price")])
        .mapped("res_id")
    )
    groups = defaultdict(list)
    for rec in env["grooming.price"].search([], order="id asc"):
        key = (rec.service_id.id, rec.species, rec.size_category)
        groups[key].append(rec)

    to_unlink = env["grooming.price"]
    for recs in groups.values():
        if len(recs) <= 1:
            continue
        recs.sort(key=lambda r: (0 if r.id in xmlid_res_ids else 1, r.id))
        keep = recs[0]
        for dup in recs[1:]:
            # Log every removal so the price that was dropped can be restored by hand
            # if a staff-edited row turns out to have been the correct one.
            _logger.warning(
                "grooming.price dedup: removing id=%s (service=%s %s/%s price=%s); keeping id=%s price=%s",
                dup.id, dup.service_id.display_name, dup.species, dup.size_category,
                dup.price, keep.id, keep.price,
            )
            to_unlink |= dup
    if to_unlink:
        to_unlink.unlink()
