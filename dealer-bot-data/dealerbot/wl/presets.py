"""Theme presets by make. These are Dealer Bot's own color choices for a look that sits well next to each make; they are NOT
official manufacturer brand colors or assets. No manufacturer logo is used anywhere: each dealer uploads its own logo.
Dealer Bot is not affiliated with, sponsored by, or endorsed by any vehicle manufacturer."""
NOTE = ("Theme presets are Dealer Bot color choices, not official manufacturer colors or logos. Dealer Bot is not affiliated with, "
        "sponsored by, or endorsed by any vehicle manufacturer. Upload your own dealership logo.")
PRESETS = [
    ("neutral", "Neutral silver (default)", "#c7c9ce", "#4f8cff"),
    ("chevrolet", "Chevrolet store", "#c7c9ce", "#d6a43a"),
    ("gmc", "GMC store", "#c9cacc", "#d0202f"),
    ("cadillac", "Cadillac store", "#d4d4d8", "#9b8455"),
    ("buick", "Buick store", "#c9ccd2", "#5b7fa6"),
    ("ford", "Ford store", "#c9ccd2", "#2a5bd7"),
    ("toyota", "Toyota store", "#cfd0d3", "#e3262f"),
    ("honda", "Honda store", "#cfd0d3", "#d22630"),
    ("nissan", "Nissan store", "#cfd0d3", "#c8102e"),
    ("hyundai", "Hyundai store", "#c9ccd2", "#2f6db5"),
    ("kia", "Kia store", "#cfd0d3", "#bb162b"),
    ("subaru", "Subaru store", "#c9ccd2", "#2d6cc0"),
    ("stellantis", "Chrysler / Dodge / Jeep / Ram store", "#c9cacc", "#c8202f"),
    ("bmw", "BMW store", "#c9ccd2", "#2f7de1"),
    ("mercedes", "Mercedes-Benz store", "#d4d4d8", "#3fa9d6"),
    ("lexus", "Lexus store", "#d4d4d8", "#8c8f94"),
]
BY_ID = {p[0]: {"id": p[0], "label": p[1], "primary": p[2], "accent": p[3]} for p in PRESETS}

def listing():
    return {"presets": [BY_ID[p[0]] for p in PRESETS], "note": NOTE}
