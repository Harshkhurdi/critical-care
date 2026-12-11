import json

import pytest

from critical_app.adapters import FetchError
from critical_app.adapters import gem_corrigenda as corrigenda


FORM = """if(bidData.b_bid_type==1) getOtherDetails(id);
    /public-bid-other-details/ /bidding/bid/viewCorrigendum/
    if(details.corrigendum) view_corrigendum_modal(id);"""
MODAL = """<h2>Corrigendum Details</h2>
    <div>Modified On: <strong>2026-11-23 15:01:11</strong></div>
    <div>Bid extended to 2026-11-27 17:00:00</div>
    <div>Bid Opening Date: 2026-11-28 17:00:00</div>
    <div>×</div><div>View(s)</div><div>×</div><div>View(s)</div>"""


@pytest.mark.parametrize("published", [True, False])
def test_check_follows_the_public_modal_only_when_the_exact_bid_has_an_amendment(monkeypatch, published):
    calls = []
    def post(session, url, content_type):
        calls.append(url)
        if content_type == "application/json":
            return json.dumps({"status": 1, "code": 200, "response": {"corrigendum": published, "representation": False}}), "d" * 64
        return MODAL, "a" * 64
    monkeypatch.setattr(corrigenda, "post_action", post)
    checked = corrigenda.check_corrigendum((None, {}, FORM, ""), {"gem_bid_id": "10164387", "gem_bid_type": "1"})
    assert calls[0] == corrigenda.DETAILS + "10164387"
    if published:
        assert calls[1:] == [corrigenda.CORRIGENDUM + "10164387"]
        assert checked["closing"] == "2026-11-27 17:00:00"
        assert checked["opening"] == "2026-11-28 17:00:00"
    else:
        assert len(calls) == 1
        assert checked["state"] == "none"


def test_unreviewed_attachments_or_multiple_times_remain_unresolved():
    for additional in ('<a href="invalid">Attachment</a>', '<p>Bid extended to 2026-11-30 17:00:00</p>'):
        with pytest.raises(FetchError) as error:
            corrigenda.parse_corrigendum(MODAL + additional)
        assert error.value.error_code == "AMENDMENT_REVIEW"


def test_dated_extensions_and_material_notice_are_distinguished():
    body = """<h2>Corrigendum Details</h2>
    <div>Modified On: 2026-11-16 10:44:09</div><div>Bid extended to 2026-12-07 11:00:00</div>
    <div>Bid Opening Date: 2026-12-08 11:00:00</div>
    <div>Modified On: 2026-11-04 12:04:16</div><div><a href="/official-example">Download</a></div>
    <div>Modified On: 2026-11-04 12:02:36</div><div>Bid extended to 2026-11-17 11:00:00</div>
    <div>Bid Opening Date: 2026-11-18 11:00:00</div>"""
    result = corrigenda.parse_corrigendum(body)
    assert result["closing"] == "2026-12-07 11:00:00"
    assert result["opening"] == "2026-12-08 11:00:00"
    assert result["material_review"] is True
    assert [row["kind"] for row in result["history"]] == ["extension", "material", "extension"]
    with pytest.raises(FetchError, match="chronology"):
        corrigenda.parse_corrigendum(body.replace("12:04:16", "12:01:00"))
