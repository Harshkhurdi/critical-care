"""Regional verification may observe only reviewed listing URLs."""

from importlib import import_module

import pytest

from critical_app.adapters import ADAPTERS, FetchError
from critical_app.auto_verify_sources import (
    REGIONAL_INSTITUTION_LISTINGS, institution_listing_kind, institution_listing_page,
)
from critical_app.verification_recovery import reviewed_stage, verification_operation


def test_regional_stage_kinds_match_migration_contract():
    revision = import_module("migrations.versions.0047_regional_listing_steps")
    assert set(revision.REGIONAL_KINDS) == set(REGIONAL_INSTITUTION_LISTINGS)
    assert set(revision.REGIONAL_KINDS).isdisjoint(revision.EXISTING_KINDS)


@pytest.mark.parametrize("kind,source", REGIONAL_INSTITUTION_LISTINGS.items())
def test_only_known_source_pages_are_reviewed(kind, source):
    page = next(iter(ADAPTERS[source].plan()))
    assert institution_listing_kind(source, page.url) == kind
    assert institution_listing_page(kind, page.url) is not None
    assert reviewed_stage(kind, page.url)
    assert verification_operation(kind, page.url, "fixture") == (page.key, page.url, "GET")
    assert institution_listing_kind("unknown-source", page.url) is None
    assert institution_listing_page(kind, "https://unreviewed.example.test/tenders") is None
    assert not reviewed_stage(kind, "https://unreviewed.example.test/tenders")
    assert not reviewed_stage(kind, page.url + "#other")
    with pytest.raises(FetchError) as denied:
        verification_operation(kind, page.url + "#other", "fixture")
    assert denied.value.error_code == "UNSUPPORTED_ROUTE"
