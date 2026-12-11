"""Core catalogs, provenance, tender evidence, and active-tender reporting."""

from alembic import op


revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE regions (
            key text PRIMARY KEY, label text NOT NULL UNIQUE, sort_order smallint NOT NULL
        );
        INSERT INTO regions VALUES
            ('punjab', 'Punjab', 1), ('chandigarh', 'Chandigarh', 2),
            ('himachal-pradesh', 'Himachal Pradesh', 3),
            ('jammu-and-kashmir', 'Jammu and Kashmir', 4),
            ('haryana', 'Haryana', 5), ('uttarakhand', 'Uttarakhand', 6);

        CREATE TABLE categories (
            key text PRIMARY KEY, label text NOT NULL UNIQUE, sort_order smallint NOT NULL
        );
        INSERT INTO categories VALUES
            ('VENTILATORS', 'Ventilators', 1), ('DEFIBRILLATORS', 'Defibrillators', 2),
            ('PATIENT_MONITORS', 'Multiparameter patient monitors', 3),
            ('C_ARM', 'C-arm imaging systems', 4),
            ('INFUSION_PUMPS', 'Syringe and infusion pumps', 5);

        CREATE TABLE sources (
            key text PRIMARY KEY, name text NOT NULL,
            region text REFERENCES regions(key),
            url text NOT NULL CHECK (url ~ '^https?://'),
            status text NOT NULL DEFAULT 'unscanned', detail text NOT NULL DEFAULT ''
        );
        CREATE TABLE tenders (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            identity_namespace text NOT NULL CHECK (btrim(identity_namespace) <> ''),
            official_id text NOT NULL CHECK (btrim(official_id) <> ''),
            title text NOT NULL CHECK (btrim(title) <> ''),
            source_key text NOT NULL REFERENCES sources(key),
            url text NOT NULL CHECK (url ~ '^https?://'),
            published timestamptz, deadline timestamptz,
            deadline_verified boolean NOT NULL DEFAULT false CHECK (NOT deadline_verified OR deadline IS NOT NULL),
            procurement_status text NOT NULL DEFAULT 'unknown'
                CHECK (procurement_status IN ('open','unknown','closed','cancelled')),
            review_state text NOT NULL DEFAULT 'review'
                CHECK (review_state IN ('review','confirmed','excluded')),
            first_seen timestamptz NOT NULL DEFAULT now(),
            UNIQUE(identity_namespace, official_id)
        );
        CREATE INDEX tender_open_deadline ON tenders(deadline)
            WHERE procurement_status = 'open' AND deadline_verified AND review_state = 'confirmed';
        CREATE INDEX tender_review ON tenders(first_seen) WHERE review_state = 'review';
        CREATE TABLE source_observations (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            source_key text NOT NULL REFERENCES sources(key),
            listing_url text NOT NULL CHECK (listing_url ~ '^https?://'),
            observation_key text NOT NULL,
            payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
            content_hash text NOT NULL,
            tender_id uuid REFERENCES tenders(id),
            observed_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(source_key, observation_key, content_hash)
        );
        CREATE INDEX observations_tender ON source_observations(tender_id, observed_at);
        CREATE TABLE tender_items (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tender_id uuid NOT NULL REFERENCES tenders(id), item_key text NOT NULL,
            description text NOT NULL, category_key text REFERENCES categories(key),
            classification text NOT NULL DEFAULT 'review'
                CHECK (classification IN ('review','confirmed','excluded')),
            evidence text, evidence_url text CHECK (evidence_url ~ '^https?://'),
            CHECK (classification <> 'confirmed' OR (
                category_key IS NOT NULL AND evidence IS NOT NULL AND btrim(evidence) <> ''
                AND evidence_url IS NOT NULL
            )),
            UNIQUE(tender_id, item_key)
        );
        CREATE INDEX confirmed_items ON tender_items(category_key,tender_id) WHERE classification = 'confirmed';
        CREATE TABLE tender_regions (
            tender_id uuid NOT NULL REFERENCES tenders(id), region_key text NOT NULL REFERENCES regions(key),
            evidence text NOT NULL CHECK (btrim(evidence) <> ''),
            evidence_url text NOT NULL CHECK (evidence_url ~ '^https?://'),
            PRIMARY KEY(tender_id, region_key)
        );
        CREATE VIEW active_tenders AS
            SELECT t.* FROM tenders t
            WHERE t.review_state = 'confirmed' AND t.procurement_status = 'open'
                AND t.deadline_verified AND t.deadline > CURRENT_TIMESTAMP
                AND EXISTS (SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed')
                AND EXISTS (SELECT FROM tender_regions r WHERE r.tender_id=t.id);
    """)


def downgrade():
    op.execute("""
        DROP VIEW active_tenders;
        DROP TABLE tender_regions, tender_items, source_observations, tenders, sources, categories, regions;
    """)
