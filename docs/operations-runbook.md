# CriticalCare daily operations

## Start and check readiness

Open `start.command` from Finder to start Next.js, FastAPI, PostgreSQL and the worker. The selected Desktop workspace uses [its local dashboard](http://127.0.0.1:3001) and a private database. Its `.runtime/loopback-ports` file contains `3001 8766`. A workspace without a port file uses ports 3000 and 8765. The Readiness panel shows the database, schema and worker status. Use `stop.command` from the same folder for controlled shutdown. Closing the dashboard tab leaves the worker running.

## Daily procurement review

1. Open Overview and select **Closing within 24 hours**. The link opens matching Verified Active records. Check the three-day, seven-day and fourteen-day views for bid preparation.
2. Open a relevant record and compare the item, quantity, same-item delivery, closing time and latest check. Review **Amendments awaiting review** before committing a quote.
3. Use **Verified Upcoming** for fully supported future openings. **Published Upcoming** shows a published window with outstanding verification. Exact closing dates displayed under a GTE conflict remain source-specific.
4. Run Quick Scan for routine discovery. Open Scan Monitor to inspect errors and pending pages. Use Coverage & Recovery to see actual methods, scope, and linked manual source workflows.
5. Use Human Assistance to open the official portal for a manual challenge. Save the official file using the portal's supported controls, then import it against the tender or as a standalone document. Review queues preserve the published source and exact affected checkpoint.

Phase 9 added a manual-only filter and counts by reason under **Linked procurement files**. Use these to locate files needing an official copy, distinguish unread content from extracted terms, and inspect the remaining review evidence. A file can remain under review after it contributes independently verified facts to a tender.

## Weekly scans and schedules

Schedules remain opt-in. A practical starting configuration is a daily Quick Scan at 09:00 IST when the Mac normally runs, with a weekly manual Comprehensive Deep Scan for selected priority regions. Use targeted Verify Existing or eligible recovery controls between scans. The current schedule form supports a single daily or weekly Quick or Standard Deep slot. Weekly Comprehensive runs can be started in Scan Monitor with the relevant region selected.

The schedule's Next Scheduled Scan and Last Enqueued labels describe local execution. An overdue slot remains pending until a worker can start a scan. The worker catches up one overdue slot after restart and advances the next due time in Asia/Kolkata. Use Scan History for the completion outcome. The Mac, local services and worker must be running for work to proceed.

## Recover without starting over

Use the current Scan Monitor or the exact old scan report. Under Source results, **Resume unfinished pages** queues eligible missing pages for that source. The active run must finish before resuming a different historical run. Completed pages, previous attempts and official observations stay available.

For linked documents, use **Recover Supported Attachments** after new extraction support is available. **Consolidate Exact Duplicate Reviews** uses protected identical bytes and the same official tender scope. The original links and one primary review remain available. Read the exact review reason before requesting another retrieval.

Once a Comprehensive run settles, use **Retry failed pages** for eligible failures in that same report. The 2 December Desktop run kept all 160 previously committed checkpoints while eligible GeM pages and newly encountered pagination completed. The saved failure and deferred entries remain available in the original report. The source diagnostics identify a same-origin NIC maintenance announcement without following its redirect.

## Storage and backup

Settings shows protected originals, budgets, cleanup history and backups. Use configurable cleanup for eligible transient data. Pin documents that need an explicit retention flag. Keep copies of complete backup bundles and their displayed SHA-256 receipt outside the working folder.

The Phase 8 complete backup was restored into a separate PostgreSQL database and separate document directory. The production app continued using its existing database. To repeat this exercise, run `./restore_backup.sh /absolute/path/to/backup.tar.gz --sha256 <saved checksum>`. Inspect the reported recovered database and evidence directory. The restore creates a distinct target and verifies the evidence hashes.

## Access and evidence limits

Record the reason shown in the coverage dashboard when a portal blocks automation. Use approved first-party shared publications and the manual import flow for restricted material. Buyer clarification, an unpublished retender relationship or legal-stage evidence can keep a record pending. These outcomes belong in the review history with the exact source and next action.
