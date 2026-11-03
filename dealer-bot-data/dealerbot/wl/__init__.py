"""White-label multi-tenant platform (Dealer Bot for dealerships).
Every tenant (dealership) is isolated: its own directory under <data>/wl/tenants/<tid>/ holding branding, connections,
encrypted credentials (per-tenant derived key), jobs, approval drafts, action log, usage log and billing state.
The tenant for every API call is resolved server-side from the credential the request carries (store token or review key),
never from a URL parameter alone. See store.py / auth.py."""
