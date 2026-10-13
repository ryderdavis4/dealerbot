"""Optional bridge: when a tenant also exists in the Dealer Bot SQLite platform (api2 / service.py), mirror each NEW inbound CRM lead into
that tenant's real inbox via service.create_lead(). create_lead only creates DRAFTS (nothing is sent; providers are OFF by default and test
leads go to the fake sink). Every failure is swallowed: the VinSolutions store stays the source of truth for this module."""
import logging
log = logging.getLogger("dealerbot.vin.bridge")


def mirror(tid, rec, is_test=False):
    """Returns platform lead id, or None if the tenant is not a platform tenant / anything fails."""
    try:
        from dealerbot import service, intake
        if not service.tenant_row(tid):
            return None
        v = rec.get("vehicle") or {}
        raw = {"first": rec.get("first"), "last": rec.get("last"), "email": rec.get("email"), "phone": rec.get("phone"), "vehicle": v,
               "comments": rec.get("comments"), "timeframe": rec.get("timeframe"), "source": rec.get("source") or "VinSolutions ADF",
               "external_id": "vin:" + str(rec.get("id"))}          # no consent field exists in ADF: sms_consent stays False
        norm = intake.normalize(raw)
        lid, dup = service.create_lead(tid, norm, "adf" if not is_test else "test", None, is_test, None, None)
        return lid
    except Exception as e:      # noqa
        log.warning("mirror failed: %s: %s", type(e).__name__, str(e)[:120])
        return None
