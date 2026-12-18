# CriticalCare remaining source automation and evidence

## Selected Desktop instance and safeguards

The selected checkout is `/Users/harshkhurdi/Desktop/critical-app` on `main`. Its local web and API run on ports 3001 and 8766. PostgreSQL uses database and role `criticalcare`, schema `0039_jammu_listing_recheck` and the checkout’s private socket on port 55432. The local web, API and scan worker were running. No scans or verification jobs were in progress. The saved schedule was off with Quick and 09:00 IST. Managed originals and backups are under `.runtime/documents` and `.runtime/backups`.

The pre-change database archive passed the archive listing check. [Desktop backup](/Users/harshkhurdi/Desktop/critical-app/.runtime/backups/pre-source-completion-20261205T222116Z.dump)

## December 12 handoff

The top navigation is live. See the [measured results](criticalcare-source-completion-results.md), [source inventory](criticalcare-source-completion-inventory.md) and [verification outcomes](criticalcare-source-completion-verification.md) for what passed and what remains.

## Starting work items

- Punjab and Haryana official listings, exact buyer scopes, PHSC and HMSCL underlying procurement files.
- Jammu and Kashmir and Chandigarh official routes, with existing AIIMS Jammu operation preserved.
- Himachal Pradesh and Uttarakhand current official listings and dedicated handling of Kichha and HNB.
- Resume applicable ESIC and BBMB pages within their original still-current search window. Use the scoped scan recovery and retain committed pages.
- Recover only new, supportable evidence from the saved current verification cohort. Store the starting records and fingerprints for final comparison.

The completed HITES archive group, HMSCL catalogue and 75-record discovery audit remain available in their existing reports.
