"""Dealer Bot competitor-pricing module (config-driven, tenant-aware, additive).

Nothing here sends anything to anyone. Every number comes from the synced public inventory files
(tenants/<id>/inventory.json, tenants/<id>/competitors/<cid>.json) or from values the dealer enters.
"""
VERSION = "1.0"
