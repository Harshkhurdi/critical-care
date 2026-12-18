# CriticalCare Tender Intelligence

CriticalCare is a Mac-local workspace for collecting and reviewing government tenders for ventilators, defibrillators, multiparameter patient monitors, C-arm systems, and syringe and infusion pumps. The delivery scope covers Punjab, Chandigarh, Himachal Pradesh, Jammu and Kashmir, Haryana, and Uttarakhand.

## Start on macOS

Install Node.js 22 or newer, `uv`, and PostgreSQL 18 command-line tools. The launcher finds Homebrew PostgreSQL 18 on Apple Silicon and Intel. Set `CRITICALCARE_PG_BIN` for a different local PostgreSQL 18 installation.

1. Open `start.command` in Finder or run `./start.command`. On first launch, setup installs project dependencies, optionally prepares offline English OCR data, builds the web app, and migrates the private database.
2. Open the address printed by the launcher. The startup panel shows measured readiness for the API, PostgreSQL, schema, worker, and optional services.
3. Open `stop.command` to stop CriticalCare's services and private PostgreSQL instance.

Next.js and FastAPI bind to loopback at ports 3000 and 8765 by default. A workspace may choose two other ports using one line in `.runtime/loopback-ports`, such as `3001 8766`. PostgreSQL uses a private project Unix socket. The worker runs separately from the browser. Closing the dashboard leaves active work with the local worker. Records, checkpoints, logs and managed files live under `.runtime/`. Core features run without a hosted model or account.

## Discover and review tenders

- **Scan Monitor** offers Quick, Standard Deep, and Comprehensive Deep scans. Standard Deep has a configurable GeM cap that defaults to eight pages per search. Preview shows the exact reviewed category, BOQ, buyer, consignee and regional searches selected for the scan, with access restrictions and dates. Comprehensive saves each next page reported by the official form. It also includes separate GeM Global Tender Enquiry and eligible NIC routes. **Verify Existing** compares saved institutional listing rows.
- Use the **Comprehensive scan region** selector to limit a run to the region’s institutional sources, state portal and matching GeM buyer and consignee searches. Himachal Pradesh, Haryana and Uttarakhand include the reviewed public seven-day closing tab. The all-source plan remains available.
- **Coverage & Recovery** shows the 30 region-and-equipment combinations, portal scope, checkpoint progress, access limits, and errors. Resume unfinished pages or retry failures after the portal's cooldown. Human Assistance directs CAPTCHA cases to the official portal for manual download and import.
- **Required procurement sources** records which authorities are registered, covered by a shared official listing, manual, or unimplemented. Successful listing checks are timestamped by method, with separate indicators for original and corrigendum routes.
- **Tenders** opens on All Discovered. Other tabs show verified active, likely active, pending review, deadline unknown, expired, cancelled or withdrawn, and excluded records. Filters, saved views, CSV and Excel exports use the selected view. **Import Tender Document** accepts an original PDF, HTML, CSV, XLS or XLSX without requiring a saved tender or URL. Uploaded evidence keeps its manual provenance.
- **Official verification** uses reviewed retrieval routes, including GeM, Bilaspur, Rishikesh, UHSR Rohtak, and IGMC Shimla. **Retry Eligible Failures** schedules transient unfinished steps. **Resume Incomplete Verification** also includes stages the earlier job did not reach. **Verify Closest Candidates** prioritizes records by the evidence already saved. **Reprocess Saved Documents** checks the retained SHA-256 and reuses the original locally. Verified Active requires the confirmed equipment and target delivery to match, a fresh official open check, an exact future deadline, and resolution of known legal changes. Open a tender to see sourced per-item totals and regional consignee quantities where available.
- **Settings** shows independent storage budgets, protected originals, pin and unpin, cleanup receipts, daily measurements, and native database and complete backups. **Insights** shows weekly activity over the available observation history, with a period of up to 365 days. Schedules run while the app is running.

Direct AIIMS Jammu automation is disabled by default. Use permitted independent GeM and CPPP publications for current evidence. Archived Jammu captures retain their original provenance. Human Assistance shows route-level holds, host restrictions, and supported public checks. The operations runbook covers the assisted browser, source configuration, and attachment replay. [Operations runbook](docs/operations-runbook.md) · [Source verification](docs/source-verification.md)

## Backup and recovery

Settings can create or download a database-only archive or a complete bundle with protected originals. Retain the displayed SHA-256 with copies moved out of the project. Test a restore with the local receipt or an independently preserved checksum:

```bash
./restore_backup.sh /absolute/path/to/backup.tar.gz
./restore_backup.sh /absolute/path/to/backup.dump --sha256 your-preserved-checksum
```

Recovery creates a separate database within the private cluster, verifies recovered originals, and prints the database name and file directory. The running database stays selected. Clearing old scan history in Settings removes eligible event logs. `reset_collected.command` is the separate typed-confirmation workflow for collected data, with an optional backup and a restartable journal. The normal launcher detects an unfinished reset.

## Checks

```bash
source scripts/local.sh
cd backend
TEST_DATABASE_URL=postgresql+psycopg:///criticalcare_test .venv/bin/python -m pytest -q
```

Create `criticalcare_test` in the private cluster before running database tests. The suite uses private schemas or temporary clusters.

Run the Python and web linters from the project root.

```bash
cd backend && uv run --locked --group lint ruff check critical_app
cd ../web && npm run lint
```

With the app running, execute the browser suite:

```bash
cd web
PLAYWRIGHT_BROWSERS_PATH=../.runtime/playwright npx playwright install --only-shell chromium
PLAYWRIGHT_BROWSERS_PATH=../.runtime/playwright npx playwright test
```

Set `CRITICALCARE_LIVE_SCAN=1` to add an explicit Deep Scan through the browser. That check contacts official sources and saves real checkpoints.

Development model and agent assignments are in [AGENTS.md](AGENTS.md).
