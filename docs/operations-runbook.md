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
  .runtime/backups/pre-0048-20261223T054121Z-pg18.tar.gz \
  957db8c85558214b9a65ba53fd955b252c2f55518679dc32ba3a51dda52e8bce
```

The December 19 normal-Terminal release gate (`.runtime/resilience-local.Y65JMB`) passed all 53,164 initial and 59,378 final physical block checksums, reached migration head `0047_regional_listing_steps`, preserved the five protected table fingerprints, passed seven API smoke checks, and completed **852 database-backed tests without failures or skips**. The earlier December 18 failure was corrected. Restricted agent sessions cannot allocate PostgreSQL shared memory (`shmat: Operation not permitted`) or reliably connect to the application loopback ports.

The later `verify_resilience.sh` also checks source-catalog idempotence, all 91 required keys, the summary and canary endpoints, and checksums after the isolated shutdown. Do not use production startup as a substitute for that isolated gate.

For supported NIC checkpoints, **Launch Assisted Browser Session** opens a temporary visible Google Chrome window. Complete the portal's human verification manually and open the selected official listing. Back in the dashboard, complete the session to record the exact listing if its publisher and contents match. Use the existing manual import workflow for unsupported routes.

The public HTTP client verifies TLS and reads `robots.txt` before unattended retrieval. An operator may set `CRITICALCARE_ROBOTS_FALLBACK_HOSTS` to a comma-separated list of reviewed exact hosts where an HTTP 5xx or malformed policy is a known publisher fault. A previous valid policy remains in force where available. Access denials, explicit robot rules, Retry-After, TLS failures and challenges still block the affected request. For a vetted CA bundle, set `CRITICALCARE_CA_BUNDLES` to a JSON object keyed by exact hostname. Each value has `path` for the absolute PEM path and `sha256` for its pinned lowercase digest. Verify the CA independently before setting it. Hostname and certificate verification still apply.

The coverage matrix distinguishes direct and mirror routes, manual access, and sources with default-off direct access. To store a per-source preference, run `source scripts/local.sh` from the project root, then `backend/.venv/bin/python scripts/source_catalog.py --enable-direct SOURCE`. Use `--disable-direct SOURCE` to turn it off. A source still needs an approved implemented direct adapter and must meet publisher access requirements. The coverage matrix shows whether a route has returned usable results.

Buyer clarification, an unpublished retender relationship or legal-stage evidence can keep a record pending even after an independent original confirms equipment. Check the verification stage trail before using Verify Closest or resuming failed stages. When a CSV or Excel export asks you to refresh, reload the register to export the current effective status and evidence.


## Optional final release and bounded replay

Use an unrestricted Mac Terminal with the application and private cluster stopped. Wait for leases to expire and settle any active scans before shutdown. The December 19 upgrade reached 0047. For the December 23 stopped backup, the independently recorded archive and control hashes are below. Use only matching evidence. If the cluster changed, stop and obtain a fresh verified physical backup with its own hashes.

```bash
export CRITICALCARE_WEB_PORT=3001 CRITICALCARE_API_PORT=8766
archive=.runtime/backups/pre-0048-20261223T054121Z-pg18.tar.gz
sha=957db8c85558214b9a65ba53fd955b252c2f55518679dc32ba3a51dda52e8bce
control=f891828016dcb526a7e2137df50e2a6cf8b6bc6281d5e9ce4b40c99bbc9ddfef
```

For verification only, run `bash scripts/finalize_release.sh "$archive" "$sha"`. It takes the service lock, checks for stopped services, runs Node transport checks, the isolated PG18 gate, lint, typecheck and build, and compares source hashes. This can update local dependencies and build artifacts.

To apply 0048 once, run the following command. It repeats the entire gate in the same invocation. Both digests must be lowercase SHA-256. The control digest must match the restored backup before startup and the stopped private cluster.

```bash
bash scripts/finalize_release.sh "$archive" "$sha" --apply-production --control-sha256 "$control"
```

The script checks physical checksums, the private data directory, 0047 schema, migration head and idle state. It compares five table fingerprints across migration to `0048_gte_deadline_precedence`, then runs `--original-limit 24 --manual-limit 48 --verification-limit 24 --attachment-limit 48 --seconds 600`. Only the public verification batch may contact publishers during replay. Inspect `before`, `after`, `delta`, `unresolved_delta_by_reason` and `worker_invocations` in the printed evidence directory’s `backlog-replay.json`. Empty polls are excluded. The script runs `./start.command --no-open`, requires data, worker and local OCR readiness from `/health` and runs Playwright with `CRITICALCARE_LIVE_SCAN=0`. On failure inspect the evidence before taking further action. Startup changes the control hash even if migration fails. Never reapply against a changed cluster.

### Verified Active recovery

For a separate replay after migration, keep only the private database running and the regular application and worker stopped.

Run the first command below to inspect the register. The second requests bounded work with the worker still stopped. The command refuses active scans, recent workers and live request leases. Keep the app stopped until the report completes.

```bash
bash scripts/replay_backlog.sh
bash scripts/replay_backlog.sh --run --original-limit 24 --manual-limit 48 --verification-limit 24 --attachment-limit 48 --seconds 600
```

The first command is read-only. The second queues protected originals with obsolete parser results, re-evaluates attributable extracted attachments, then checks status and runs bilingual OCR. It can make official requests only in the verification batch. Use `--verification-limit 0` for local processing alone. Original and manual limits default to zero. Each limit caps queue additions for that action and worker invocations, including previously queued work of the same type. One job may take several steps. The time budget is soft and unfinished work remains queued. A decrease in the manual count alone may indicate files awaiting processing. Check attachment states and completed outcomes.

The worker first checks for local recovery after 20 minutes and then hourly. It skips a pass when storage is low, the advisory lock is busy, a scan is queued or running, verification is due or running, or attachments are queued or running. Each idle pass queues at most four protected originals, eight attributable manual attachments and four local PDFs for OCR when both language models are ready. It reuses version and review checks and makes no publisher requests. Existing workers process the files.

The ordinary worker checks for stale eligible GeM bids after 30 seconds and every 15 minutes thereafter, up to 12 bids per pass. Refresh starts after six days. The existing seven-day freshness requirement still applies. A recovered exact time can trigger a new official check. A local replay never renews status. A changed listing needs fresh full evidence. Portal access holds, active leases, operator decisions, retry limits and unresolved legal stages remain in force. Other authorities require their own supported official status route or operator verification.

In Scan Monitor, **Refresh Stale Open Tenders** and **Reprocess Saved Originals** each request up to 20 jobs. **Run Local OCR on Manual PDFs** and **Reprocess Extracted Manual Attachments** each request up to 48 files. The ordinary worker must be running for dashboard jobs. The register lists the outstanding requirements beside each candidate.

`unresolved_by_reason` counts each gap once per unresolved tender, including likely-active records. `included_by_reason` also covers terminal and out-of-scope dispositions. Counts overlap. The delta is after minus before. An OCR request or a new delivery address alone cannot establish eligibility. Inspect the seven required counts and any additional reasons before restarting the ordinary app.

Optional Hindi OCR is provisioned from the reviewed Tesseract 4.1.0 release commit by `backend/.venv/bin/python scripts/install_hindi_ocr.py`. Git verifies the pinned tree/blob and the installer verifies the typed blob hash, computes SHA-256, limits the model size and tests actual engine initialization before replacement. No language file or checksum is assumed from a failed download. The local file + independently supplied SHA-256 setup path remains available. The English model is already supported; Hindi availability must be measured after installation.

## Publisher checks and route recovery

The 19 December five-source report records a retryable HTTP 500 at GMSH and a TLS verification failure at Nerchowk. The older GMSH audits specifically identify robots.txt. The five-source report does not distinguish a policy failure from a listing failure. New diagnostics name the policy endpoint on HTTP, access and TLS failures. No public server fault or missing certificate has been confirmed from the restricted terminal.

Before a live check, inspect existing holds, publisher permission and host pacing. Use only a permitted route. Leave operator preferences and stored holds intact.

- **GMSH Sector 16** uses `https://chdpr.gov.in/robots.txt` before `/advertisments/tenders`. A listing 500 remains a failed page. Use Retry failed pages after eligibility. Automatic retries are capped at three total page attempts with backoff and publisher delays. Only after reviewing a recurring policy server fault may an operator include the exact host `chdpr.gov.in` in `CRITICALCARE_ROBOTS_FALLBACK_HOSTS` before starting the worker. This setting is off by default. An eligible 5xx or unreadable policy can reuse the last valid in-process policy only. No cached policy means no fallback. Explicit exclusions, authentication, challenges, legal denials, publisher delays and TLS errors stop retrieval. Revalidation and assisted preflight always require a fresh policy check.
- **SLBSGMCH Nerchowk** uses `https://www.slbsgmchmandi.com/robots.txt` before `/tender`. Inspect the certificate chain, validity period, hostname and local clock in a normal Mac terminal. If a missing issuer is confirmed, obtain the intermediate from its issuing CA, independently verify its fingerprint and pin the exact certificate-only PEM file with its SHA-256. An example of the configuration shape is `{"www.slbsgmchmandi.com":{"path":"/absolute/path/to/issuer.pem","sha256":"<64 lowercase hex digits>"}}` for `CRITICALCARE_CA_BUNDLES`. Keep the variable unset until reviewed. Retry under the same gates and compare the result. A wrong name or expired certificate needs publisher correction. No CA was installed in this change. The assisted helper receives only the matching verified PEM bytes over its private pipe. Node adds them to its default roots for that origin only. Chrome and Node keep certificate checks on. This does not enable a new assisted route for Nerchowk.
- **NHM Himachal and MAMC Agroha** have parsers but remain manual on their direct hosts. Their last recorded robots checks returned 403 on `nhm.hp.gov.in` and `mamc.edu.in`. Use the reviewed HP or Haryana eTenders route. **SKIMS** remains configured for the Imports, Purchase I and Purchase II registers on `skims.ac.in` subject to fresh checks for each route. The latest restricted terminal could not resolve these hosts. No permission change was inferred.
- **Discovery** uses existing organisation and buyer queries. The GeM AIIMS ministry and Jammu buyer searches are wider than a single verified facility. The HP medical education parent covers the reviewed AIMSS and KNSH branches. Rajouri also requires a matching college title under the reviewed district hospital chain. Haryana Health uses reviewed Civil Surgeon branches and keeps direct opt-in off by default. A successful parent check alone does not establish a buyer, delivery site, original document or active bid.

### Human-assisted capture boundaries

Human Assistance shows current NIC entry checkpoints on seven hosts, including separate CPPP eProcure and ePublish routes. Compare source, page key and method, the active hold reason, the last successful route probe and any human capture. No recorded hold says nothing about current reachability. Date windows and follow-up pages are distinct. A confirmed capture saves one observation set, retains the automatic cooldown and queues no follow-up. Test & Clear only clears the exact eligible listing. An authorization check against a host hold still requires documented publisher approval and expires within 24 hours.

Current assisted sessions require an exact saved GET checkpoint with a CAPTCHA hold, a successful strict robots check, a human challenge response and explicit dashboard confirmation within 150 seconds. No authentication, automation of challenges, arbitrary navigation, storage state or persistent cookies are permitted. The organisation index must have one visible `table#table` with S.No, Organisation Name and Tender Count. The operator follows the one displayed, same-origin count link for the selected issuer (1–50). Only the published link is usable. Never edit session parameters. Results must match all six reviewed columns, the published count and organisation chain. WAF challenges and unexpected redirects end the session.

The following contracts still require live review. Use the supported manual portal and import flow in the meantime. Capture only permitted factual fields. Keep search tokens, challenge answers, cookies and session URLs out of logs, fixtures and evidence. Before enabling a new route, verify its exact HTTPS action, method, path, query keys, form fields, visible table selector, ordered headers, date timezone, pagination and explicit empty result marker. Reject changed layouts, duplicate IDs, hidden data, login prompts and partial tables. Require a sanitized successful example and rejection tests for every new parser.

| Workflow | Required route and evidence |
| --- | --- |
| Defence eProcurement | Start at `https://defproc.gov.in/nicgep/app`. Review public Advanced Search and Archive separately. Verify the operator-selected search, challenge form action and result route. Require tender ID, reference, organisation chain, title, publication, closing and opening fields. Do not infer a unit location. |
| IREPS | Start at `https://www.ireps.gov.in/` and select anonymous Search E-Tenders. Verify organisation, department, item and date filters, the exact results action, tender number, issuing unit, title, closing date and time, status and row count. Purchase order searches require a separate review. |
| GMC Hamirpur | Start at `https://www.rgmchamirpur.org/index.php`. Resolve robots redirect and publisher challenge through authorized review first. Confirm the tender index path, unique listing container, row reference, notice type, dates and same-origin original link. |
| NIC NIT and BOQ | From the exact tender detail, verify the tender ID, file role, filename, size, published version, download action and permission for each file. Require confirmation per file, bounded bytes, MIME and file signature checks, digest and parent binding. The current listing helper disables downloads. |
| NIC cancelled and retendered notices | Review the publisher's cancellation list (including `WebCancelledTenderLists` where published) and retender search separately. Require exact original tender ID, issuer, action, effective date and explicit replacement ID or notice. Reused titles and missing search results cannot establish a cancellation or successor. |

### Bounded local attachment replay

After isolated validation, with the regular worker stopped, use `bash scripts/replay_backlog.sh --run --verification-limit 0 --attachment-limit 48 --seconds 300` for a local-only OCR batch. Both language models must actually initialize. The batch selects eligible protected PDFs, respects review decisions, verifies stored digests and reuses completed page evidence. Time and invocation limits can leave documents queued. Inspect the extraction-state breakdown and before/after counts before another batch. The previous 19 December report queued one local OCR document. Its 287 manual attachments include work beyond OCR. No current eligible count can be inferred from that report. An extracted address or deadline alone never satisfies the Verified Active gate.
