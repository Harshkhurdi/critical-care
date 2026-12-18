# CriticalCare Tender Intelligence

Build clean-room in this repository. Keep the application on macOS loopback with Next.js, FastAPI, and PostgreSQL. Use official procurement sources within their access rules. Show actual data, observed source coverage, and measured subsystem readiness. Keep development models separate from the application runtime. The local stack requires no hosted model calls.

## Model assignments

Use GPT-6.3 Astra Extra High as the lead for regular development and integration. Apply these assignments when available.

| Work | Model | Reasoning |
| --- | --- | --- |
| System architecture and shared contracts | GPT-6.3 Astra | Max |
| Python crawler framework | GPT-6.3 Astra | Extra High |
| Individual official procurement adapters | GPT-6.2 Sol | High |
| PostgreSQL schema and optimization | GPT-6.3 Astra | Extra High |
| Database implementation against an agreed design | GPT-6.2 Sol | High |
| PDF extraction, document processing, and OCR | GPT-6.2 Sol | Extra High |
| Equipment classification and deduplication | GPT-6.3 Astra | Max |
| Human-assisted CAPTCHA workflow | GPT-6.2 Sol | High |
| API and worker architecture | GPT-6.3 Astra | Extra High |
| Dashboard design and interaction architecture | GPT-6.3 Astra | High |
| Dashboard components, filters, and bounded API or worker implementation | GPT-6.2 Sol | High |
| Automated tests | GPT-6.2 Sol | Extra High |
| Difficult integration, debugging, and final independent audit | GPT-6.3 Astra | Max |

## Delegation

Define shared interfaces, data contracts, and acceptance criteria before delegating. Parallelize substantial independent workstreams with distinct file ownership. Use Ultra for work of that kind when the host offers it. Give each agent a bounded task and request its changed files, verification evidence, and limitations. The lead owns integration and verifies normal entry points. Ask an independent GPT-6.3 Astra Max agent to review accuracy, coverage, and reliability before declaring the complete system ready. If usage limits interrupt the agents, carry forward verified work and disclose the review gaps.
