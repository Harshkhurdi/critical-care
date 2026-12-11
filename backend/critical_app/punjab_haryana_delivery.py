"""Official campus identities used only to interpret contractual delivery addresses."""


PUNJAB_HARYANA_CAMPUSES = (
    (
        "Punjab Institute of Liver and Biliary Sciences, Mohali", "Punjab", "Sahibzada Ajit Singh Nagar",
        r"\b(?:pilbs|punjab institute of liver (?:and|&) biliary sciences)\b",
        r"\b(?:mohali|s\.?\s*a\.?\s*s\.?\s*nagar|sahibzada ajit singh nagar)\b",
        "https://pilbs.punjab.gov.in/en/", (),
    ),
    (
        "BBMB Hospital Nangal", "Punjab", "Rupnagar",
        r"\b(?:bbmb|bhakra beas management board)\s+hospital\b",
        r"\bnangal\b", "https://bbmb.gov.in/telephonedirectory.htm", (),
    ),
    (
        "Northern Railway Divisional Hospital Firozpur", "Punjab", "Firozpur",
        r"\b(?:(?:northern )?railway (?:divisional )?hospital"
        r"|divisional hospital(?=[ /,.-]+(?:firozpur|ferozepur|ferozpur|fzr)\b))\b",
        r"\b(?:firozpur|ferozepur|ferozpur|fzr)\b",
        "https://nr.indianrailways.gov.in/ministry/our-division/preview/906", (),
    ),
    (
        "Military Hospital Jalandhar", "Punjab", "Jalandhar",
        r"\bmilitary hospital[ ,.-]+jalandhar\b",
        r"\bjalandhar\b", "https://jalandhar.nic.in/places-of-interest/", (),
    ),
    (
        "Civil Hospital Faridkot", "Punjab", "Faridkot",
        r"\b(?:civil|district) hospital[ ,.-]+faridkot\b",
        r"\bfaridkot\b", "https://faridkot.nic.in/public-utility-category/hospital/", (),
    ),
    (
        "Civil Hospital Hoshiarpur", "Punjab", "Hoshiarpur",
        r"\b(?:civil|district) hospital[ ,.-]+hoshiarpur\b",
        r"\bhoshiarpur\b", "https://hoshiarpur.nic.in/public-utility/civil-hospital-hoshiarpur/", (),
    ),
    (
        "Maharaja Agrasen Medical College, Agroha", "Haryana", "Hisar",
        r"\b(?:mamc|maharaja agrasen medical college)\b",
        r"\bagroha\b", "https://mamc.edu.in/contact/", (),
    ),
    (
        "Civil Hospital Ambala Cantt", "Haryana", "Ambala",
        r"\bcivil hospital[ ,.-]+ambala[ ,.-]+(?:cantt|cantonment)\b",
        r"\bambala\b", "https://ambala.gov.in/public-utility/civil-hospital-ambala-cantt/", (),
    ),
)
