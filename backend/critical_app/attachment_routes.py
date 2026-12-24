"""Reviewed route and format boundaries for official attachment downloads."""

from dataclasses import dataclass
from pathlib import PurePosixPath
import re
from urllib.parse import urlsplit

from critical_app.attachment_access import reviewed_buyer_file
from critical_app.portal_route_policy import ACCESS_BLOCKS


MARKETPLACE = "mkp.gem.gov.in"
FULFILMENT = "fulfilment.gem.gov.in"
BIDPLUS = "bidplus.gem.gov.in"
FILE_NAME = r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,210}"
UPLOAD_DATE = r"20[0-9]{2}/(?:[1-9]|0[1-9]|1[0-2])/(?:[1-9]|0[1-9]|[12][0-9]|3[01])"
ORDER_PREFIX = r"/uploaded_documents/[0-9]{1,9}/[0-9]{1,9}/[0-9]{1,9}/OrderItem"
BOQ_CSV = re.compile(rf"{ORDER_PREFIX}/BoqLineItemsDocument/{UPLOAD_DATE}/{FILE_NAME}\.csv", re.I)
BOQ_PDF = re.compile(rf"{ORDER_PREFIX}/BoqDocument/{UPLOAD_DATE}/{FILE_NAME}\.pdf", re.I)
SPEC_PDF = re.compile(
    rf"/catalog_data/catalog_support_document/buyer_documents/[0-9]{{1,12}}/"
    rf"[0-9]{{1,9}}/[0-9]{{1,9}}/[0-9]{{1,9}}/CatalogAttrs/SpecificationDocument/"
    rf"{UPLOAD_DATE}/{FILE_NAME}\.pdf", re.I,
)
CORRIGENDUM = re.compile(r"/bidding/(?:buyer|bid)/showcorrigendumpdf/[1-9][0-9]{0,17}/[1-9][0-9]{0,17}")
ACCESS_CODES = ACCESS_BLOCKS
REGION_TEXT = re.compile(r"himachal|uttarakhand|garhwal|rishikesh|bilaspur|shimla|dehradun|haldwani", re.I)
PROCUREMENT_TEXT = re.compile(r"\b(?:icu|critical care|emergency|radiology|medical|hospital)\b", re.I)


@dataclass(frozen=True)
class Route:
    role: str
    kind: str
    access: str
    explanation: str


def audited_url(value):
    if not isinstance(value, str) or len(value) > 1600 or not value.isprintable():
        return None
    try:
        url = urlsplit(value)
    except ValueError:
        return None
    if url.scheme != "https" or url.fragment or url.netloc not in {MARKETPLACE, FULFILMENT, BIDPLUS}:
        return None
    if url.netloc == MARKETPLACE and url.path.startswith(("/uploaded_documents/", "/catalog_data/")):
        return url.geturl()
    if url.netloc == FULFILMENT and url.path == "/contract/slafds":
        return url.geturl()
    if url.netloc == BIDPLUS and url.path.startswith(("/bidding/buyer/showcorrigendumpdf/", "/bidding/bid/showcorrigendumpdf/")):
        return url.geturl()
    return None


def attachment_route(value):
    url = urlsplit(value)
    if url.netloc == MARKETPLACE:
        for pattern, role, kind in (
            (BOQ_CSV, "boq_line_items", "csv"), (BOQ_PDF, "boq_document", "pdf"),
            (SPEC_PDF, "product_specification", "pdf"),
        ):
            if not url.query and not url.fragment and pattern.fullmatch(url.path):
                return Route(role, kind, "public_robots_required", "Public Marketplace file linked in an official original.")
        return Route("marketplace_document", "unknown", "manual", "This Marketplace path needs an access and format review.")
    if url.netloc == FULFILMENT:
        reviewed = reviewed_buyer_file(value)
        if reviewed:
            return Route("buyer_terms", reviewed[1], "public_robots_required",
                         "Public buyer terms with the exact parent bid in the reviewed download path.")
        kind = PurePosixPath(url.query).suffix.lstrip(".").lower() or "unknown"
        detail = (
            "The buyer-terms endpoint requires a route-specific access review before automated retrieval."
            if kind == "pdf" else "This buyer-terms format and endpoint require manual review."
        )
        return Route("buyer_terms", kind, "manual", detail)
    if url.netloc == BIDPLUS and CORRIGENDUM.fullmatch(url.path) and not url.query:
        return Route("corrigendum", "pdf", "manual", "This buyer-view corrigendum needs review in the official portal.")
    return Route("linked_document", "unknown", "manual", "This route needs manual access and format review.")
