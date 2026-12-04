# -*- coding: utf-8 -*-
from odoo import models, fields

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    grooming_detangling_fee = fields.Float(
        string="Detangling Fee",
        config_parameter='grooming.detangling_fee',
        default=100000.0,
        help="Default detangling fee applied when a pet has matted coat."
    )
    grooming_handling_fee = fields.Float(
        string="Handling Fee",
        config_parameter='grooming.handling_fee',
        default=50000.0,
        help="Fee charged for difficult pets handling."
    )
    grooming_late_pickup_fee = fields.Float(
        string="Late Pickup Fee (per Hour)",
        config_parameter='grooming.late_pickup_fee',
        default=20000.0,
        help="Hourly fee for late pickups."
    )
    grooming_madam_phone = fields.Char(
        string="Madam WhatsApp Number",
        config_parameter='grooming.madam_phone',
        default="+255786627873",
        help="WhatsApp phone number of Madam Lucy to receive grooming completion reports."
    )
    grooming_boss_phone = fields.Char(
        string="Boss WhatsApp Number",
        config_parameter='grooming.boss_phone',
        default="+255719498263",
        help="WhatsApp phone number of Boss (Stephan) to receive grooming completion reports."
    )
    grooming_test_mode = fields.Boolean(
        string="Grooming WhatsApp Test Mode",
        config_parameter='grooming.test_mode',
        default=True,
        help="If checked, reports are sent strictly to the test phone number instead of live Madam/Boss numbers."
    )
    grooming_test_phone = fields.Char(
        string="Test WhatsApp Number",
        config_parameter='grooming.test_phone',
        default="+254114882341",
        help="Phone number used exclusively during testing (e.g., Fiston Ntare +254114882341)."
    )
