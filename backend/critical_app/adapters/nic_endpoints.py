"""Verified NIC application endpoints and their maintenance redirect."""

from urllib.parse import urljoin, urlsplit, urlunsplit


PORTALS = {
    "cppp": "https://eprocure.gov.in/eprocure/app",
    "cppp-epublish": "https://eprocure.gov.in/epublish/app",
    "punjab-eproc": "https://eproc.punjab.gov.in/nicgep/app",
    "chandigarh-etenders": "https://etenders.chd.nic.in/nicgep/app",
    "hp-etenders": "https://hptenders.gov.in/nicgep/app",
    "jk-etenders": "https://jktenders.gov.in/nicgep/app",
    "haryana-etenders": "https://etenders.hry.nic.in/nicgep/app",
    "uttarakhand-etenders": "https://uktenders.gov.in/nicgep/app",
}


def is_nic_maintenance_redirect(url: str, location: str) -> bool:
    source = urlsplit(url)
    authority = source.netloc.lower()
    if urlunsplit((source.scheme, authority, source.path, "", "")) not in PORTALS.values():
        return False

    try:
        target = urlsplit(urljoin(url, location))
    except ValueError:
        return False
    return (target.scheme, target.netloc.lower(), target.path, target.query, target.fragment) == (
        "https", authority, "/Announcement.html", "", "",
    )
