# CriticalCare daily operations

## Start and check readiness

Open `start.command` from Finder to start Next.js, FastAPI, PostgreSQL and the worker. The selected Desktop workspace uses [its local dashboard](http://127.0.0.1:3001) and a private database. Its `.runtime/loopback-ports` file contains `3001 8766`. A workspace without a port file uses ports 3000 and 8765. The Readiness panel reports saved data, worker heartbeat, scanning availability and scheduling separately. Use `stop.command` from the same folder for controlled shutdown. Closing the dashboard tab leaves the worker running.

## Daily procurement review

1. Open Overview and select **Closing within 24 hours**. The link opens matching Verified Active records. Check the three-day, seven-day and fourteen-day views for bid preparation.
2. Open a relevant record and compare the item, quantity, same-item delivery, closing time and latest check. Review **Amendments awaiting review** before committing a quote.
3. Use **Verified Upcoming** for fully supported future openings. **Published Upcoming** shows a published window with outstanding verification. Exact closing dates displayed under a GTE conflict remain source-specific.
4. Run Quick Scan for routine discovery. Preview a Comprehensive regional plan to see its buyers, consignees, scope, restrictions and expected starting pages. Use Coverage & Recovery to see measured capabilities and manual workflows.
5. Use Human Assistance to open the official portal for a manual challenge. Save the official file using the portal's supported controls, then import it against the tender or as a standalone document. Review queues preserve the published source and exact affected checkpoint.

Phase 9 added a manual-only filter and counts by reason under **Linked procurement files**. Use these to locate files needing an official copy, distinguish unread content from extracted terms, and inspect the remaining review evidence. A file can remain under review after it contributes independently verified facts to a tender.

## Weekly scans and schedules

Schedules remain opt-in. A practical starting configuration is a daily Quick Scan at 09:00 IST when the Mac normally runs, with a weekly manual Comprehensive Deep Scan for selected priority regions. Use targeted Verify Existing or eligible recovery controls between scans. The current schedule form supports a single daily or weekly Quick or Standard Deep slot. Weekly Comprehensive runs can be started in Scan Monitor with the relevant region selected.

The schedule's Next Scheduled Scan and Last Enqueued labels describe local execution. An overdue slot remains pending until a worker can start a scan. The worker catches up one overdue slot after restart and advances the next due time in Asia/Kolkata. Use Scan History for the completion outcome. The Mac, local services and worker must be running for work to proceed.

## Recover without starting over

Use the current Scan Monitor or the exact old scan report. Under Source results, **Resume unfinished pages** queues eligible missing pages for that source. The active run must finish before resuming a different historical run. Completed pages, previous attempts and official observations stay available.

For linked documents, **Reprocess Extracted Manual Attachments** queues eligible reviews with protected local copies. The worker checks the stored digest and uses the tender and published role to decide which fields the file supports. Unresolved identity, conflicting terms and incomplete originals remain in the review queue. **Consolidate Exact Duplicate Reviews** uses protected identical bytes and the same official tender scope. The original links and one primary review remain available.

Once a Comprehensive run settles, use **Retry failed pages** for eligible failures in that same report. The 2 December Desktop run kept all 160 previously committed checkpoints while eligible GeM pages and newly encountered pagination completed. The saved failure and deferred entries remain available in the original report. The source diagnostics identify a same-origin NIC maintenance announcement without following its redirect.

If HITES changes its register while a scan is in progress, open the finished scan report and use **Reconcile Changed Results** on the HITES result. The follow-up starts at a reviewed starting page and links to the original scan. Tender details show separately published lot deadlines when available.

## Storage and backup

Settings shows protected originals, budgets, cleanup history and backups. Use configurable cleanup for eligible transient data. Pin documents that need an explicit retention flag. Keep copies of complete backup bundles and their displayed SHA-256 receipt outside the working folder.

The Phase 8 complete backup was restored into a separate PostgreSQL database and separate document directory. The production app continued using its existing database. To repeat this exercise, run `./restore_backup.sh /absolute/path/to/backup.tar.gz --sha256 <saved checksum>`. Inspect the reported recovered database and evidence directory. The restore creates a distinct target and verifies the evidence hashes.

## Access and evidence limits

Open **Portal access holds** in Human Assistance to see the checkpoint, method and cooldown. A route hold allows sibling checkpoints to continue subject to shared host pacing. **Test & Clear** probes an eligible saved public route once. A verified response clears that route. Authentication, publisher policy, and host-level restrictions remain enforced. Use a permitted shared publication or manual import where required.

Legacy host restrictions are not automatically downgraded by migration 0044: a historical page failure alone cannot establish that the publisher refused only that listing. Retain documented authorization and use the existing exact-route revalidation where supported. HITES listing work uses the actual `api.hllhites.com` request host for pacing and access gates while retaining the saved public listing URL. Historical HITES Jhajjar archive matching that requires additional GeM originals is held for separately authorized retrieval; do not treat this as a complete archive scan.

## Validate the resilience upgrade before production migration

Run from the project directory in an ordinary local macOS Terminal. The command restores the pinned physical backup into a private, separate cluster and stops that cluster on exit; it does not launch the application worker or migrate the production database. The output prints the isolated evidence directory. This requires the installed PostgreSQL 18 tools and backend virtual environment.

```bash
bash scripts/verify_resilience.sh \
  .runtime/backups/pre-resilience-upgrade-20261215T054327Z-pg18-cluster.tar.gz \
  74a720571db98e0f60134745b911d4cc6877cd28b2ed6149a3ade08db156f24d
```

The archive restore and copied page-checksum phase passed during the December 18 continuation. Starting PostgreSQL under the restricted agent session failed with `shmat: Operation not permitted`; the migration and database integration phases therefore remain unverified. The desktop browser checks also need a normal local session. Do not use production startup as a substitute for the isolated migration test.

For supported NIC checkpoints, **Launch Assisted Browser Session** opens a temporary visible Google Chrome window. Complete the portal's human verification manually and open the selected official listing. Back in the dashboard, complete the session to record the exact listing if its publisher and contents match. Use the existing manual import workflow for unsupported routes.

The public HTTP client verifies TLS and reads `robots.txt` before unattended retrieval. An operator may set `CRITICALCARE_ROBOTS_FALLBACK_HOSTS` to a comma-separated list of reviewed exact hosts where an HTTP 5xx or malformed policy is a known publisher fault. A previous valid policy remains in force where available. Access denials, explicit robot rules, Retry-After, TLS failures and challenges still block the affected request. For a vetted CA bundle, set `CRITICALCARE_CA_BUNDLES` to a JSON object keyed by exact hostname. Each value has `path` for the absolute PEM path and `sha256` for its pinned lowercase digest. Verify the CA independently before setting it. Hostname and certificate verification still apply.

The coverage matrix distinguishes direct and mirror routes, manual access, and sources with default-off direct access. To store a per-source preference, run `source scripts/local.sh` from the project root, then `backend/.venv/bin/python scripts/source_catalog.py --enable-direct SOURCE`. Use `--disable-direct SOURCE` to turn it off. A source still needs an approved implemented direct adapter and must meet publisher access requirements. The coverage matrix shows whether a route has returned usable results.

Buyer clarification, an unpublished retender relationship or legal-stage evidence can keep a record pending even after an independent original confirms equipment. Check the verification stage trail before using Verify Closest or resuming failed stages. When a CSV or Excel export asks you to refresh, reload the register to export the current effective status and evidence.
