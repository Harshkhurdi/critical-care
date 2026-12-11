from datetime import datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from critical_app import auto_verify as worker
from critical_app.auto_verify_sources import IST
from critical_app.database import database_engine
from critical_app.verification import VerificationInput, record_verification
from tests.test_auto_verify import BASE, BID, GEM, LIST, REF, pdf, run_to_finish, seed
from tests.test_foundation import migrate, test_schema


def operator_check(tender, url):
    record_verification(tender, VerificationInput(status="open", source_url=url,
        deadline_date="2099-12-01", deadline_time="17:00", notes="Checked the published status and closing instant."))


def manual_open():
    tender = seed()
    operator_check(tender, BID)
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            UPDATE tenders SET verification_at=now()-interval '3 days',review_state='confirmed';
            UPDATE tender_verifications SET checked_at=now()-interval '3 days';
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
                SELECT id,'line','Ventilator','VENTILATORS','confirmed','Official line',url FROM tenders;
            INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url)
                SELECT id,'punjab','Official delivery address',url FROM tenders;
        """)
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 1
    return tender


def holds():
    with database_engine().connect() as conn:
        return set(conn.exec_driver_sql("SELECT kind,url FROM pending_tender_legal_review").all())


def test_changed_listing_and_linked_notice_each_require_the_source_to_be_checked(test_schema):
    migrate()
    tender = manual_open()
    related = BASE + "change.pdf"
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            UPDATE source_observations SET legal_change_at=clock_timestamp();
            INSERT INTO verification_listing_changes SELECT tender_id,legal_change_at FROM source_observations;
        """)
        job = conn.scalar(text("INSERT INTO verification_jobs(tender_id,action) VALUES(:id,'verify') RETURNING id"), {"id":tender})
        worker.add_step(conn,job,"related",related)
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
    assert holds() == {("listing_change", LIST), ("amendment", related)}
    operator_check(tender, BID)
    assert holds() == {("listing_change", LIST), ("amendment", related)}
    operator_check(tender, LIST)
    assert holds() == {("amendment", related)}
    operator_check(tender, related)
    assert holds() == set()
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 1


@pytest.mark.parametrize("status",["cancelled","withdrawn"])
def test_later_explicit_notice_supersedes_manual_open_with_matching_identity(test_schema,monkeypatch,tmp_path,status):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tender = manual_open()
    related = BASE + "terminal.pdf"
    published = (datetime.now(IST) - timedelta(days=1)).strftime("%d-%m-%Y")
    notice = pdf(["Bid Number: "+REF, "Corrigendum Date: "+published, "Tender Status: "+status])
    original = pdf(["Bid Number: "+REF, "Item Category: ICU Ventilator", "Closing Date: 01-12-2099 17:00"])
    monkeypatch.setattr(worker,"retrieve_document",lambda url: (notice if url==related else original,"pdf"))
    monkeypatch.setattr(worker,"fetch_listing",lambda *_: ([{"key":"known","reference":REF,"url":BID,
        "linked_notices":[{"url":related}]}],"a"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tender,action="verify"))
    run_to_finish(tender)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT procurement_status,deadline_date::text FROM tenders").one()==(status,"2099-12-01")
        assert conn.exec_driver_sql("SELECT status FROM tender_verifications").scalar_one()=="open"
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one()==0
        assert conn.exec_driver_sql("SELECT source_url FROM verification_evidence WHERE field='effective_terminal_status'").scalar_one()==related


def test_same_day_date_only_terminal_is_held_and_listing_absence_preserves_manual_open(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tender = manual_open()
    operator_check(tender, BID)
    day = datetime.now(IST).strftime("%d-%m-%Y")
    original = pdf(["Bid Number: "+REF, "Dated: "+day, "Tender Status: Withdrawn","Item Category: ICU Ventilator"])
    monkeypatch.setattr(worker,"retrieve_document",lambda _: (original,"pdf"))
    monkeypatch.setattr(worker,"fetch_listing",lambda *_: ([],"a"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tender,action="verify"))
    run_to_finish(tender)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT procurement_status,deadline_date::text FROM tenders").one()==("open","2099-12-01")
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one()==0
    assert holds()=={("amendment",BID)}
    operator_check(tender, BID)
    assert holds()==set()


def test_gem_pending_survives_generic_manual_check_and_an_older_cached_result(test_schema):
    migrate()
    tender = manual_open()
    details = "https://bidplus.gem.gov.in/public-bid-other-details/12345"
    notice = "https://bidplus.gem.gov.in/bidding/bid/viewCorrigendum/12345"
    with database_engine().begin() as conn:
        job = conn.execute(text("INSERT INTO verification_jobs(tender_id,action) VALUES(:id,'verify') RETURNING id,tender_id"),
                           {"id":tender}).mappings().one()
        now = datetime.now(IST)
        worker.evidence(conn,job,"gem_corrigendum_pending","Unresolved","GeM","Known amendment",details,"a"*64,now)
        worker.evidence(conn,job,"gem_corrigendum_result","none","GeM","Cached lookup",details,"b"*64,now-timedelta(seconds=1))
    operator_check(tender,GEM)
    assert holds()=={("amendment",notice)}
    with database_engine().begin() as conn:
        worker.evidence(conn,job,"gem_corrigendum_result","extension","GeM","Reviewed amended close",notice,"c"*64)
    assert holds()==set()


def test_changed_listing_requires_post_change_retrieval_and_matching_legal_stages(test_schema):
    migrate()
    tender = manual_open()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            UPDATE source_observations SET legal_change_at=clock_timestamp();
            INSERT INTO verification_listing_changes SELECT tender_id,legal_change_at FROM source_observations;
        """)
        job = conn.execute(text("INSERT INTO verification_jobs(tender_id,action) VALUES(:id,'verify') RETURNING id,tender_id"),
                           {"id":tender}).mappings().one()
        conn.execute(text("""INSERT INTO verification_steps(job_id,kind,url,state,digest,evidence_checked_at)
            VALUES(:job,'document',:bid,'complete','source hash',now()-interval '1 day'),
                  (:job,'bilaspur_listing',:list,'complete','listing hash',clock_timestamp())"""),
                     {"job":job["id"],"bid":BID,"list":LIST})
        worker.evidence(conn,job,"corrigenda_listing","0 linked notices","Tender row","No notices",LIST,"b"*64)
    assert holds()=={("listing_change",LIST)}
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE verification_steps SET evidence_checked_at=clock_timestamp() WHERE kind='document'")
    assert holds()==set()


def test_migration_preserves_old_unattributed_listing_change(test_schema):
    cfg=Config("alembic.ini")
    command.upgrade(cfg,"0018_equipment_destinations")
    tender=seed()
    with database_engine().begin() as conn:
        conn.execute(text("INSERT INTO verification_listing_changes VALUES(:id,clock_timestamp())"),{"id":tender})
    migrate()
    assert holds()=={("listing_change",LIST)}
    command.downgrade(cfg,"0018_equipment_destinations")
    migrate()
    assert holds()=={("listing_change",LIST)}


def test_gem_advanced_change_accepts_full_exact_bid_check_and_keeps_separate_mirror(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tender=seed("gem",GEM)
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE source_observations SET listing_url=:url,legal_change_at=clock_timestamp()"),
                     {"url":worker.gem.ADVANCED})
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES ('mirror','Mirror','https://aiimsbilaspur.edu.in')")
        conn.execute(text("""INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id,legal_change_at)
            VALUES('mirror',:url,'mirror','{}','h',:id,clock_timestamp())"""),{"url":LIST,"id":tender})
    assert holds()=={("listing_change",worker.gem.ADVANCED),("listing_change",LIST)}
    original=pdf(["Bid Number: "+REF,"Item Category: Syringe Pump","Consignee Address: Hospital, Punjab",
                  "Closing Date: 01-12-2099 17:00:00"])
    monkeypatch.setattr(worker,"retrieve_document",lambda _: (original,"pdf"))
    monkeypatch.setattr(worker,"fetch_listing",lambda *_: ([{"reference":REF,"url":GEM,
        "source_end_timestamp":"2099-12-01T17:00:00Z","gem_amendment":{"state":"none",
        "url":"https://bidplus.gem.gov.in/public-bid-other-details/12345","digest":"a"*64}}],"b"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tender,action="recheck_status"))
    run_to_finish(tender)
    assert ("listing_change",worker.gem.ADVANCED) in holds()
    worker.enqueue(worker.VerificationRequest(tender_id=tender,action="verify"))
    run_to_finish(tender)
    assert holds()=={("listing_change",LIST)}
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE verification_evidence SET value='GEM/2020/B/999' WHERE field='ongoing_listing'")
    assert ("listing_change",worker.gem.ADVANCED) in holds()


def test_unreviewed_attachments_have_distinct_listing_and_exact_href_review_paths(test_schema):
    migrate()
    tender=manual_open()
    unsupported=BASE.replace("sites/default/files/","procurement/")+"unreviewed.pdf"
    with database_engine().begin() as conn:
        job=conn.execute(text("""INSERT INTO verification_jobs(tender_id,action) VALUES(:id,'verify')
            RETURNING id,tender_id"""),{"id":tender}).mappings().one()
        worker.related_steps(conn,job,{"linked_notices":[{"url":unsupported}]*21}, LIST)
        worker.related_steps(conn,job,{"unreviewed_related_count":2}, worker.gem.ADVANCED)
    assert {url for _,url in holds() if url.startswith("https://")}=={LIST,worker.gem.ADVANCED}
    operator_check(tender,LIST)
    assert ("amendment",worker.gem.ADVANCED) in holds()
    operator_check(tender,worker.gem.ADVANCED)
    assert len(holds())==1 and next(iter(holds()))[1].startswith("unsupported:")
    operator_check(tender,unsupported)
    assert holds()==set()
