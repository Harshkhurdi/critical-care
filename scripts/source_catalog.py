"""Register reviewed official sources while preserving saved observations."""

import argparse
import os
from pathlib import Path
import sys

import psycopg

# Local startup and the historical Jammu importer run from outside the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from critical_app.adapters import ADAPTERS
from critical_app.source_capabilities import DIRECT_OPT_IN_SOURCES, SOURCE_REGISTRY, direct_available

LISTING_URL = SOURCE_REGISTRY["aiims-jammu"]["url"]


def connect():
    if not os.environ.get("PGHOST"):
        raise RuntimeError("Load scripts/local.sh first to select the private PostgreSQL instance.")
    return psycopg.connect(dbname="criticalcare")


def seed(connection):
    rows = [
        (key, entry.get("registry_name", entry["name"]), entry["region"], entry["url"],
         entry["initial_status"], entry["initial_detail"])
        for key, entry in SOURCE_REGISTRY.items()
    ]
    configured = [
        key for key, entry in SOURCE_REGISTRY.items()
        if entry.get("clear_stale_manual_only") and key in ADAPTERS and entry["direct_policy"] == "configured"
    ]
    with connection.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO sources (key,name,region,url,status,detail)
            VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT (key) DO UPDATE SET url=EXCLUDED.url
            WHERE sources.key<>'aiims-jammu' AND sources.url IS DISTINCT FROM EXCLUDED.url
        """, rows)
        cursor.executemany("""
            UPDATE sources SET status=%s,detail=CASE WHEN detail='' THEN %s ELSE detail END
            WHERE key=%s AND status='unscanned'
        """, [(status, detail, key) for key, _, _, _, status, detail in rows
              if status in {"manual_only", "permission_required"}])
        # Only explicitly reviewed connectors can supersede a legacy manual marker.
        # Saved access holds, detail, opt-in preferences and observed statuses stay intact.
        cursor.execute("""
            UPDATE sources SET status='unscanned'
            WHERE key=ANY(%s) AND status='manual_only'
        """, (configured,))
        cursor.execute("""
            UPDATE sources SET status='user_disabled'
            WHERE key='aiims-jammu' AND status<>'user_disabled'
        """)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    direct = parser.add_mutually_exclusive_group()
    direct.add_argument("--enable-direct", metavar="SOURCE", help="Store direct retrieval opt-in for a reviewed source.")
    direct.add_argument("--disable-direct", metavar="SOURCE", help="Turn off a source's direct retrieval opt-in.")
    args = parser.parse_args()
    source = args.enable_direct if args.enable_direct is not None else args.disable_direct
    if source is None:
        with connect() as connection:
            seed(connection)
        return

    if source not in DIRECT_OPT_IN_SOURCES:
        parser.error(f"source must be one of {', '.join(sorted(DIRECT_OPT_IN_SOURCES))}")
    enabled = args.enable_direct is not None
    with connect() as connection:
        record = connection.execute("""
            UPDATE sources SET direct_opt_in=%s WHERE key=%s RETURNING status
        """, (enabled, source)).fetchone()
        if not record:
            parser.error(f"{source} is absent from the local source registry")
    print(f"Direct opt-in is {'on' if enabled else 'off'} for {source}.")
    if enabled and not direct_available(source, {"status": record[0], "direct_opt_in": enabled}, ADAPTERS):
        print("Preference saved. Direct retrieval requires a reviewed adapter and permission for the institutional route.")


if __name__ == "__main__":
    main()
