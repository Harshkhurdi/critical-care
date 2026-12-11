from critical_app.adapters import ADAPTERS, FetchedPage
from critical_app.database import database_engine
from tests.test_foundation import migrate, test_schema


def test_institution_mirror_and_gem_keep_one_uuid_and_both_origins(test_schema):
    migrate()
    gem = ADAPTERS["gem"]
    institute = ADAPTERS["aiims-bilaspur"]
    reference = "GEM/2026/B/8049724"
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES
                ('gem','GeM','https://bidplus.gem.gov.in/all-bids'),
                ('aiims-bilaspur','Fixture','https://aiimsbilaspur.edu.in/procurement/niq')
        """)
        conn.exec_driver_sql("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
                VALUES ('aiims-bilaspur:original',%s,'Mirror record','aiims-bilaspur',
                        'https://aiimsbilaspur.edu.in/procurement/niq');
        """, (reference,))
        saved = str(conn.exec_driver_sql("SELECT id FROM tenders").scalar_one())
        for adapter in (gem, institute):
            page = adapter.plan()[0]
            row = {"key": "observed-key", "reference": reference, "categories": ["INFUSION_PUMPS"], "url": page.url}
            result = adapter.persist(conn.connection.driver_connection, FetchedPage([row], 100, "hash", page))
            assert result.tender_ids == [saved]
        assert conn.exec_driver_sql("SELECT count(*) FROM tenders").scalar_one() == 1
        assert conn.exec_driver_sql("SELECT count(DISTINCT source_key) FROM source_observations").scalar_one() == 2
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
