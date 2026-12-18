"""Original GeM schedules reviewed against PGIMER's linked BOQs and specifications."""

NEHRU_STORES = (
    "160012, Store Officer Central Stores Nehru Hospital, Post Graduate Institute of Medical "
    "Education and Research, Sector 12, Chandigarh"
)

BINDINGS = (
    {
        "source": "gem", "listing_id": "GEM/2026/B/8275216",
        "url": "https://bidplus.gem.gov.in/showbidDocument/10167076",
        "digest": "5dd8309218c2ac2ede35b61f47a222633a93f8657e670c4dab27cad6ba339c4b",
        "reference": "GEM/2026/B/8275216",
        "first_page": "Page 1 · Bid Details", "published": "09-12-2026",
        "original_deadline": "30-12-2026 12:00:00",
        "item_page": "Page 5 · Defibrillator with external pacers, BOQ item 1",
        "delivery_page": "Page 5 · Defibrillator consignee schedule",
        "destination": NEHRU_STORES,
        "delivery_clause": "Central Stores, Nehru Hospital, PGIMER Chandigarh 160012. Two units in 90 days.",
        "lines": (("Defibrillator with external pacers", "DEFIBRILLATORS", 2),),
        "scope_note": "BOQ line 1 is for two units. The 68 listed units include accessories and maintenance.",
    },
    {
        "source": "gem", "listing_id": "GEM/2026/B/8333049",
        "url": "https://bidplus.gem.gov.in/showbidDocument/10234467",
        "digest": "3cbad82956459b7d7f8255731fb06a692e529a54c431d882ccf712a81dd69d96",
        "reference": "GEM/2026/B/8333049",
        "first_page": "Page 1 · Bid Details and Defibrillator BOQ title", "published": "10-12-2026",
        "original_deadline": "31-12-2026 11:00:00",
        "item_page": "Page 5 · DEFIRILATOR, BOQ item 1",
        "delivery_page": "Page 5 · DEFIRILATOR consignee schedule",
        "destination": NEHRU_STORES,
        "delivery_clause": "Central Stores, Nehru Hospital, PGIMER Chandigarh 160012. Three units in 90 days.",
        "lines": (("Defibrillator (listed as DEFIRILATOR)", "DEFIBRILLATORS", 3),),
        "scope_note": "The BOQ title and specification confirm three defibrillators. The 45-unit total includes accessories and maintenance.",
    },
)
