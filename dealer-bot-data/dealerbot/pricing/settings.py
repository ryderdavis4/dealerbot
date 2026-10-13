"""Dealer-editable pricing rules. Every value here is a RULE the dealer sets, not data about the market.
Defaults are deliberately neutral; cost-related fields default to None so no margin is ever invented."""
DEFAULTS = {
    "tolerance_abs": 200,          # $ gap inside which we call it "at market"
    "tolerance_pct": 0.5,          # % of our price; the larger of the two applies
    "split_above_pct": 3.0,        # gaps larger than this % of our price get "split the difference" first
    "aged_days": 90,               # days since the dealer's published inventory date to count a unit as aged
    "raise_min_gap": 500,          # only suggest raising when we are lower by at least this much ($)
    "raise_share_pct": 50,         # share of the gap to take when raising
    "max_step_pct": 5.0,           # never suggest a single drop bigger than this % of our price
    "undercut_buffer": 0,          # $ to sit under (positive) the competitor when matching
    "floor_pct_of_msrp": None,     # optional floor for units without a unit floor, % of MSRP
    "min_gross": None,             # optional minimum gross ($) over cost when a cost is known
    "default_cost_pct_of_msrp": None,  # optional dealer ASSUMPTION for cost when no unit cost is entered
    "holdback_pct_of_msrp": None,  # optional dealer ASSUMPTION: holdback deducted from cost, % of MSRP
    "mileage_band_size": None,     # unused; bands are fixed (see engine.MILEAGE_BANDS)
    "event_min_abs": 200,          # $ change that counts as a real price move (smaller = fee/stack noise)
    "event_min_pct": 0.5,          # % of price; the larger of the two applies
    "fresh_hours": 8,              # data older than this is "stale" (6h resync + slack)
    "very_stale_hours": 14,
}
SPEC = {  # key -> (type, min, max, label, help)
    "tolerance_abs": ("num", 0, 5000, "At-market tolerance ($)", "Gaps smaller than this (or the % below) are treated as at market."),
    "tolerance_pct": ("num", 0, 10, "At-market tolerance (%)", "Percent of your price; the larger of $ and % applies."),
    "split_above_pct": ("num", 0.5, 30, "Split the difference above (%)", "Bigger gaps get a split-the-difference step first."),
    "aged_days": ("int", 15, 720, "Aged unit after (days)", "Uses the inventory date the dealer site publishes."),
    "raise_min_gap": ("num", 0, 20000, "Suggest a raise when lower by ($)", "Minimum room before a raise is suggested."),
    "raise_share_pct": ("num", 0, 100, "Share of room to take when raising (%)", "50 = raise halfway to the competitor."),
    "max_step_pct": ("num", 0.5, 30, "Largest single drop (%)", "Guardrail on any suggested price drop."),
    "undercut_buffer": ("num", -5000, 5000, "Match buffer ($)", "Positive = sit this far under the competitor when matching."),
    "floor_pct_of_msrp": ("num", 30, 130, "Floor for units without a floor (% of MSRP)", "Optional. Leave blank for no rule."),
    "min_gross": ("num", 0, 50000, "Minimum gross over cost ($)", "Optional. Applies only where a cost is known."),
    "default_cost_pct_of_msrp": ("num", 30, 130, "Assumed cost (% of MSRP)", "Optional assumption used when no unit cost is entered. Labeled as an assumption everywhere."),
    "holdback_pct_of_msrp": ("num", 0, 10, "Holdback assumption (% of MSRP)", "Optional. Deducted from cost. Labeled as an assumption."),
    "event_min_abs": ("num", 0, 5000, "Price move counts at ($)", "Smaller changes (e.g. a $122 fee line) are logged but not alerted."),
    "event_min_pct": ("num", 0, 10, "Price move counts at (%)", "The larger of $ and % applies."),
    "fresh_hours": ("num", 1, 72, "Data is stale after (hours)", "Synced prices older than this are flagged."),
    "very_stale_hours": ("num", 2, 168, "Data is very stale after (hours)", ""),
}

def validate(patch):
    """Returns (clean, errors). None/'' clears an optional value back to its default."""
    clean, errs = {}, []
    for k, v in (patch or {}).items():
        if k not in SPEC:
            errs.append(f"unknown setting: {k}"); continue
        typ, lo, hi, *_ = SPEC[k]
        if v in (None, ""):
            clean[k] = DEFAULTS[k]; continue
        try:
            x = float(v)
        except (TypeError, ValueError):
            errs.append(f"{k}: number expected"); continue
        if x != x or x in (float("inf"), float("-inf")) or x < lo or x > hi:
            errs.append(f"{k}: must be between {lo} and {hi}"); continue
        clean[k] = int(x) if typ == "int" else x
    return clean, errs

def merged(saved):
    s = dict(DEFAULTS)
    for k, v in (saved or {}).items():
        if k in DEFAULTS:
            s[k] = v
    return s
