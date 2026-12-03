# -*- coding: utf-8 -*-

SANDBOX_BASE_URL = "http://102.223.19.6:8010"
LIVE_BASE_URL = "https://secure.payguard.tz"

# Per Wooble API v1.2 Section 14.3 & Section 16
SUPPORTED_CURRENCIES = ("TZS", "USD")
MNO_MAX_AMOUNT_TZS = 5_000_000
REQUEST_TIMEOUT = 35  # Section 15: at least 30 seconds

DEFAULT_PAYMENT_METHOD_CODES = {
    "wooble_mpesa",
    "wooble_tigo",
    "wooble_airtel",
    "wooble_card",
}

# Map Odoo payment.method.code -> Wooble MNO `provider` enum (case-sensitive!)
MNO_PROVIDER_MAP = {
    "wooble_mpesa": "Mpesa",
    "wooble_tigo": "Tigo",
    "wooble_airtel": "Airtel",
}

MNO_LABELS = {
    "wooble_mpesa": "Vodacom M-Pesa",
    "wooble_tigo": "Mixx by Yas (Tigo Pesa)",
    "wooble_airtel": "Airtel Money",
    "wooble_card": "Visa / Mastercard",
}

# Wooble transaction statuses (Section 12 & Section 16.3/16.4)
PAYMENT_STATUS_MAPPING = {
    "done": ("SUCCESS", "SETTLED"),
    "pending": ("PENDING", "ON_HOLD"),
    "cancel": ("EXPIRED",),
    "error": ("FAILED", "REFUNDED", "REVERSED"),
}
