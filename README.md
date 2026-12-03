# GovMap.us

<img width="975" height="283" alt="image" src="https://github.com/user-attachments/assets/75e24029-21c9-4501-9e41-4b97de882381" />

<img width="975" height="283" alt="image" src="https://github.com/user-attachments/assets/cb86aa69-3cde-4e54-b2e0-44500704efd0" />


"The search engine of the US Government."

Govmap is a comprehensive, modern and mobile-compatible web app that makes the entire US federal, state and local governments easy to understand for orgs, businesses and everyday Americans. GovMap presents real, verified, public data — who represents you, how they vote, who runs the agencies that govern you, where the money goes, and how a bill moves from introduction through signing through judicial challenge — in a clean, digestible format, extended to the full process of American government.


> From City Council to Congress.

**Status:** pre-launch. The federal legislative application is running on a self-hosted platform at **https://govmap.us**. See [CODE-MANIFEST.md](CODE-MANIFEST.md) for the current build log and phase checklist.

The [platform roadmap](docs/platform-roadmap.md) proposes the next hardening
and data-expansion waves: federal coverage and history, then state and local,
with explicit correctness, security and release gates.

## Mission

Govmap.us aims to be a modern, nonpartisan, transparent civic tool that gives every American a clear, real-time view of their entire  government — who represents them, how they vote, who runs the agencies that govern them, where the money goes, and how laws move through all three branches.

## Critical design principles

- **Nonpartisan above all else** — the moment it looks politically aligned, half the users are gone. 
- **Data only** — no editorializing, no spin. Let the records speak. Every published fact links back to its official source.
- **Plain English** — no legal, legislative, or bureaucratic jargon anywhere in the UI.
- **Mobile-first** — most users will discover and use this on their phone.
- **Open methodology** — how data is sourced, normalized, and displayed is documented publicly so it cannot be credibly called biased.
- **All three branches** — Legislative, Executive, and Judicial are treated as equal pillars of the product.

## Scope

| Branch | What it covers | Update cadence |
| --- | --- | --- |
| Legislative | 535 members of Congress, bills, votes, committees, ZIP-to-district lookup, the FEC candidate catalog and election dates, candidate campaign finance, and documented accountability records | Every 30 min in session, daily otherwise |
| Executive | Federal agencies and their budgets, presidential documents, rules and proposed rules, the Compilation of Presidential Documents, and civilian Senate nominations | Agencies weekly, Federal Register and Compilation daily, nominations every 6 hours |
| Judicial | Article III judges and their service, courts, vacancies, judicial nominations, federal court and Supreme Court opinions | Daily judges and vacancies, court opinions every 6 hours, Supreme Court three times a day |

State and local layers (state legislatures, governors, city councils, state courts) extend the same model once the federal build is stable. Full source list, cadences, and JSON output contracts are in [CODE-MANIFEST.md](CODE-MANIFEST.md).

The product's signature feature is the **full bill pipeline**: a single timeline connecting a bill's introduction (Congress.gov) through signature or veto (Federal Register) through any judicial challenge. It is not built yet: a court citation alone does not prove a challenge, so it waits on evidenced relationships (see the federal gap register). No other civic tool currently connects all three stages in one view.

## Where things stand right now

The project is deliberately being proven on the **federal slice** before it's widened: members, bills, votes, committees, campaign finance, the FEC candidate catalog and election dates, accountability records and ZIP-to-district lookup, plus the Executive branch's agency budgets, presidential documents and rules, and Senate nominations, and the Judicial branch's judges, courts, vacancies and recent opinions, backed by Postgres and source-specific refresh jobs. The federal build is closed out for now; what is still missing — and why — is listed in the [federal gap register](docs/platform-roadmap.md#federal-closeout-and-gap-register). Production moved to a self-hosted deployment platform on 2026-11-09. Reliability, recovery and environment isolation take priority over expanding the product.

Two things are intentionally **on hold**, not forgotten:

- **LLM/plain-English summarization** — the AI/LLM feature set (bill summaries, EO summaries, opinion summaries, natural-language search) is deferred. GovMap ships with raw, sourced data only until there's a human review process that can actually keep pace with it. See [AGENTS.md](AGENTS.md) for the current boundary.
- **Caching (Redis)** — not wired in yet. It gets added when an endpoint actually needs it, not before.

## Data approach

Every pipeline follows the same three-layer contract:

1. **Source pipeline** — one script per source, isolated. Pull, handle that source's auth/pagination/rate limits, validate shape and write raw staging JSON. Refresh orchestration records the outcome in the Postgres `pipeline_status` table.
2. **Normalization** — map raw fields to the canonical schema, resolve cross-source IDs (Bioguide ID for federal legislative people, OCD ID for state/local, FIPS for geography, CGAC for agencies), enforce ISO 8601 on every date, write to Postgres.
3. **JSON output** — a database query serialized to the canonical output file/endpoint, consumed by the frontend.

Nothing skips a layer. The full identifier and normalization rules are non-negotiable and documented in [AGENTS.md](AGENTS.md).

Bill text is stored in PostgreSQL against its bill-detail refresh revision,
not cached forever. After a detail refresh, the next text view fetches the
latest readable official version again within the existing upstream budgets.
Older cached rows are refreshed lazily after migration `0016`; there is no
bulk refetch. A failed refresh retains the old stored copy without presenting
it as current. A concurrent detail change returns a retryable unavailable
response. This does not expand the scheduled bill coverage or promise instant
updates to every bill upstream.

## Tech stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.13, FastAPI, SQLAlchemy (async), Alembic |
| Database | PostgreSQL |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 3, Node.js 24 |
| Pipelines | Python scripts, one per source, scheduled via APScheduler |
| Infrastructure | Self-hosted deployment platform; Docker Compose resources reached through Cloudflare Tunnel (`cloudflared`), no application host ports; GitHub Actions for CI, manual deployment |

Self-hosting is the current low-cost deployment choice. Application containers and persistent data are managed by the deployment platform; backups must also exist outside that server.

## Sites & branding

Data lists have their own compact search and sorting controls, independent of
global search. Extra filters expand on demand; search updates automatically.
Bills, votes and FEC candidate lists filter stored records before pagination,
and paging preserves scroll instead of returning to the top. Detail lists that
contain only recent or bounded records explicitly label that search scope.
Local list criteria stay in the URL; filtering a chart's data table leaves the
chart and its source coverage unchanged.

GovMap serves the whole app on one host:

- **govmap.us** — the app itself: the Federal overview at `/` (`frontend/app/page.tsx`), a three-branch dashboard of Congress, the Executive branch and the federal courts; the Congress map at `/map` (`frontend/app/map/page.tsx`); and members, bills and votes alongside. Every data source, its publisher and its last successful refresh are listed on the public data pipeline status page at `/status` (`frontend/app/status/page.tsx`, backed by `GET /api/sources`). The old `/congress` path permanently redirects to `/map`.
- **govmap.us/about**, **/support**, **/security**, **/privacy** — the project pages: mission and coverage, donations, security and transparency, and privacy.
- **dev.govmap.us** — the separate test environment, protected by Cloudflare Access and seeded from a production snapshot.

The `/elections` workspace shows FEC candidate registrations and a reported
election-date calendar, not ballot certification or results. FEC all-day event
ends are converted from exclusive to inclusive calendar dates; timed events use
the publisher's local dates. Older unverified event end dates remain hidden
until the updated calendar pipeline completes a successful refresh. `/money`
provides a partial candidate-finance view from FEC bulk summaries: it compares reported
gross receipts for the same office, finance cycle and report-through date.
Authorized-committee transfers can double-count activity. Missing candidates
are not assumed to have zero activity, and donor-area rankings, individual
contributor analytics and independent expenditures are not yet integrated.
The FEC candidate ID is a source identity, not a replacement for Bioguide.
Candidates in both workspaces link to existing congressional profiles only
when their exact FEC ID appears in the Bioguide crosswalk. All stored IDs are
considered, including older IDs from a different office and former members;
names are never used to guess an identity. Unknown or conflicting matches
remain explicitly unlinked. Profile links open in place and preserve the
workspace underneath; matching does not depend on the Elections catalog refresh.
Candidate-finance details also show the crosswalk's unambiguous FEC IDs and
which finance-cycle summaries are loaded for each. The crosswalk may be
incomplete; missing summaries do not mean zero activity, and different IDs or
cycles must not be added together without reconciliation.
The candidate detail also offers an on-demand FEC Schedule A aggregate by
reported contributor state. It covers itemized receipts only; record counts
are not unique contributors, reported states do not establish residence or
district, and unitemized amounts are excluded. This view makes one shared-budget
FEC request when explicitly loaded and does not store or expose donor identities.

The main search and candidate filters accept partial words in any order:
`CROCKETT jas` and `jas crockett` both match `Jasmine Crockett`. Every entered
word must match; commas and whitespace separate words, while `%` and `_` are
literal characters, not wildcards. The main search also accepts exact Bioguide
and crosswalk FEC IDs, and retains bill-ID and state-code lookup.

Navigation uses relative paths defined in `frontend/lib/site-config.ts`. Separate `app.govmap.us` and `api.govmap.us` hosts are not part of the current deployment. Browser `/api/*` requests are forwarded by Next.js to the private backend.

The visual signature — the Capitol photo under a navy scrim with white text — lives in `frontend/components/PageBanner.tsx` and is shared by the footer and page banners. Pages follow the system Light/Dark setting unless a theme is chosen from **Settings** in the header. The top bar and navigation blade, including its mobile search, use light surfaces in Light mode and dark surfaces in Dark mode; banners, the footer and the workspace status bar keep the navy-and-white look. Dashboard panels, data states and charts live in `frontend/components/dashboard/`.

The universal navigation groups destinations into Explore government,
Congress & legislation, Elections & campaign money, and Sources & GovMap.
Planned work stays in a separate **Coming next** disclosure. **Settings** is
a separate dropdown for System/Light/Dark, the saved home area, sign-in
availability, problem reports and privacy. Sign-in remains explicitly coming
soon; no authentication is implemented.

All data workspaces and their detail pages, including `/status`, share the
Congress legend, House/Senate balance and local/Washington clocks along the
bottom. Chamber data is requested on workspace navigation; loading and failed
requests are explicit, with a retry instead of invented counts. Layout spacing
and map geometry reserve the bar's height and the device safe area.
About, Support, Security and Privacy retain the branded GovMap footer instead.

The map remembers its chamber, position and selected seat in this browser.
**Reset** zooms back out to the national House view without clearing the saved home ZIP.
Member details expand in place; **Back** retraces a detail step and **Close**
returns to the originating view. Direct member-page links still work independently.
See the [Privacy page](https://govmap.us/privacy) for local-storage behavior.

Brand assets live in `frontend/public/` (`logo-dark.png`, `logo-light.png` — full lockups with an opaque background baked in, meant for full-bleed placement, not floating over an arbitrary background color). The favicon (`frontend/app/icon.png`) is a square crop of just the Capitol mark from the dark logo, generated because no standalone icon-only asset existed yet — a proper source mark would give a cleaner result and is a fine thing to swap in later.

**Links:** `siteConfig.socialLinks` and `contactEmail` hold the official `@govmapus` accounts and `support@govmap.us`; `supportLinks` holds the three donation platforms (Ko-fi, Buy Me a Coffee, Liberapay) shown on `/support`. Only real, owned accounts are listed.

## Local development

Prerequisites: Python 3.13, Node.js 24, and Docker (for local Postgres — or point `DATABASE_URL` at any Postgres 16 instance).

```bash
# 1. Start Postgres
docker compose up -d

# 2. Backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
python -m app.pipelines.congress_legislators   # pull + validate + stage
python -m app.normalize.members                # normalize + load into Postgres
uvicorn app.main:app --reload                  # http://localhost:8000

# 3. Frontend (separate terminal)
cd frontend
cp .env.example .env.local
npm install
npm run dev                                    # http://localhost:3000
```

Visit `http://localhost:3000/members` — it should list current members of Congress, pulled from the `unitedstates/congress-legislators` GitHub repo, normalized, and served through the API. Marketing and platform routes use the same local host, just as they do in production.

## Production deployment

### Security-update validation

The production cutover used `e1e082a`, including the committed frontend
lockfile and the Next.js 16 / Node.js 24 upgrade.
[CI run 42605361712](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42605361712)
passed for that exact commit, including backend lint/tests, frontend lint,
route type generation, TypeScript checking, the production build and the
dependency audit. The frontend installs with `npm ci`.

On 2026-11-09, the scheduler-switch changes were merged to `main` as
`118e1ab3fbd01451b5574cc406f8948f813c151c`.
[CI run 42704119369](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42704119369)
passed for that merge commit. The operator reported deploying the merged
branch to production; confirm the SHA in the deployment log matches the
CI-tested commit before relying on that release identity.

For subsequent releases, develop and validate on `dev` before promotion to
`main`. Check CI for both the tested development commit and the resulting
production commit: a merge can give `main` a different SHA. The **Lint**
workflow audits development dependencies as well as runtime dependencies;
any vulnerability or audit-service error fails CI.
Fix findings rather than using `npm audit fix --force` or ignoring exit codes.
The **Frontend lockfile** workflow and `frontend-security-<commit SHA>`
artifacts support deliberate lockfile updates; commit the reviewed lockfile
and rerun CI before deploying it.

Backend dependencies follow the same rule:
1. Edit the top-level pins in `backend/requirements.in`, never
   `requirements.txt` directly.
2. The Lint workflow's `backend-audit` job recompiles the hash-locked install
   set on Linux/Python 3.13, keeping the committed pins, and uploads it as
   `backend-lock-<commit SHA>`. It warns when that differs from the committed
   lock.
3. Review that file, commit it as `backend/requirements.txt`, and rerun CI.

The image installs with `--require-hashes`, so a package or hash missing from
the lock fails the build. The same workflow audits the lock exactly as
committed and fails on any `pip-audit` finding and on any fixable high or
critical vulnerability in the built images. Base images are pinned by digest
and Actions by commit SHA. Dependabot opens weekly grouped bump PRs against
`dev`.

ESLint 9 is retained for the current React/import plugins' declared peer
compatibility. It is end-of-life; the deprecation warning remains a tooling
support limitation, not evidence that the dependency audit passed.

The legacy GitHub Deploy workflow is disabled; keep it disabled, keep
auto-deploy off, and use manual deployments. Its file is also retired in code:
it no longer triggers on push, accepts only a manual dispatch and has
read-only repository permissions, so re-enabling it by mistake cannot
auto-deploy. Deployment is not yet
automatically gated on CI; require passing checks for the release SHA,
recoverable off-server backups and an explicit manual deployment.

### Deployment topology and configuration

The deployment uses [docker-compose.PaaS.yml](docker-compose.PaaS.yml), with
seven services: `postgres`, `backend`, `worker`, `frontend`, `cloudflared`,
`backup` and `pgbackrest`. The two backup schedulers are opt-in; see the
[backup service guide](docs/backup-service.md). For a
revision containing this renamed file, update each resource's repository
Compose path after that revision is available on its branch and before a
manual deployment. A running resource is not changed by the repository rename.

| Environment | Git branch | Public hostname | Cloudflare tunnel | Current state |
| --- | --- | --- | --- | --- |
| Production | `main` | `govmap.us` | `govmap-prod` | Live and checked |
| Test | `dev` | `dev.govmap.us` | `govmap-dev` | Snapshot restored; Access and application checks passed |

Each environment must have its own deployment resource, private Compose
network, Postgres volume, log volume, database password and tunnel token.
Do not share production volumes or service-name aliases with the test
environment. Container names change on redeploy; identify the current
resource's containers before running operational commands.

- Leave the resource's **Domains** fields empty for this tunnel-only setup.
- Publish only the frontend: the tunnel's public application route points
  to **HTTP `frontend:3000`**, with no path restriction. Do not publish
  Postgres or add a separate backend hostname.
- The proxied DNS CNAME for each hostname must target that environment's
  **current Tunnel ID** followed by `.cfargotunnel.com`. A new route can
  leave a pre-existing DNS record pointing at a deleted tunnel, causing
  error 1033 even while the new connector is healthy. Check both the route
  and DNS target after any tunnel replacement.
- Use one connector per tunnel for this single-instance deployment. Never
  reuse the production tunnel token for test; that creates a production
  replica rather than a separate environment.

Set variables on the appropriate deployment resource, not in shared
project/team configuration that could also affect production:

| Variable | Production | Test |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | Production-only secret | Separate secret; preserve the password if retaining an existing database |
| `CLOUDFLARE_TUNNEL_TOKEN` | `govmap-prod` token | `govmap-dev` token |
| `NEXT_PUBLIC_API_URL` (build) | `http://backend:8000` | `http://backend:8000` |
| `NEXT_PUBLIC_APP_URL` (build) | `https://govmap.us` | `https://dev.govmap.us` |
| `NEXT_PUBLIC_MARKETING_URL` (build) | `https://govmap.us` | `https://dev.govmap.us` |
| `CORS_ORIGINS` | `https://govmap.us` | `https://dev.govmap.us` |
| `SCHEDULER_ENABLED` (runtime, worker) | `true` (default) | `false` for the approved snapshot-only setup |
| `API_*` / `WORKER_*` `_REQUESTS_PER_HOUR` (runtime) | Defaults (see below) | Defaults; separate source keys keep test off production quotas |
| `NEXT_PUBLIC_TURNSTILE_SITE_KEY` (build) / `TURNSTILE_SECRET_KEY` (runtime) | Paired production widget keys | Separate paired test widget keys, or both empty behind restricted test access |
| `API_DOCS_ENABLED` (runtime) | `false` (default) | `false`; enable only temporarily for schema inspection, then redeploy with it off |
| `CONGRESS_GOV_API_KEY`, `FEC_API_KEY`, `GOVINFO_API_KEY`, `HUD_API_TOKEN` | Production credentials | Separate credentials if running keyed refreshes; do not compete for production API quotas |

Build variables require a frontend rebuild, not just a container restart.
`NEXT_PUBLIC_API_URL` is used by the build-time API rewrite; do not set it to
the public frontend hostname, which would proxy requests back to themselves.
The frontend also has `API_INTERNAL_URL=http://backend:8000` at runtime.
Keep `INTERNAL_USER` and `INTERNAL_PASSWORD` empty unless deliberately
configuring authenticated internal operations.

The backend runs Alembic migrations before serving. Scheduled refreshes run in
the separate `worker` service from the same image; the backend's own scheduler
is fixed off in the Compose file, so exactly one process schedules refreshes.
The backend image has no shell or `cat`; invoke Python commands directly and
retrieve log files with `docker cp`. It runs as uid/gid `1000:1000`, matching
the expected ownership from the previous image. Before updating an existing
deployment, verify its log and worker-staging volumes and their contents are
writable by that uid/gid; ownership may differ if changed manually.
`SCHEDULER_ENABLED` controls the worker and defaults to `true`, preserving
production's scheduled refreshes. Set it explicitly to `false` on
snapshot-only test resources: the worker then logs that scheduled refreshes
are disabled and stays idle without connecting to the database. Invalid
boolean values fail settings validation. Missing API keys **do not disable the
scheduler**; keyed jobs record failures and unkeyed jobs can still fetch data.
This switch controls background scheduling only, not CLI refreshes,
request-triggered fetches or application writes.

The worker never migrates. With scheduling enabled, it waits up to five
minutes for the database to reach the Alembic revision built into its image
(the backend applies it), then logs its registered scheduler job count. If the
revision does not arrive, it exits and the restart policy retries; it never
writes to a schema it was not built for. Its health check reads a heartbeat
file touched every 30 seconds, so a blocked event loop turns it unhealthy; a
healthy worker does not mean refreshes succeed, which `source_runs` shows. On
stop it gives refreshes in flight 15 seconds, within a 30-second grace period,
to record their outcome; a cancelled run is recorded as `abandoned`. It gets
the database, source-key, alert and refresh settings, not the API's CORS,
proxy, internal-operations or Turnstile settings. It logs to `worker.log`
beside the API's `app.log` in the `govmap-logs` volume;
`python -m app.logsctl clear-logs` empties both. Its staging JSON lives in the
worker-only `worker-staging` volume, so a redeploy between the 07:00 UTC
members refresh and the 08:00/09:00 sponsored-bill and finance refreshes no
longer leaves them without the legislators file they read. A new volume is
empty until the next members refresh; run
`docker compose exec worker python -m app.pipelines.refresh members` to seed it
sooner.

Run manual refreshes in the worker:
`docker compose exec worker python -m app.pipelines.refresh <source>` (or
`all`). A per-source advisory lock records an overlapping run as `skipped`
rather than loading the same source twice.

Each time the worker starts it runs, in registry order, every source that has
never completed a fully successful run (no `last_success` in
`pipeline_status`), plus `nominations` while its detail backlog is non-zero,
recorded with trigger `startup`. A new database, a source added by a release,
or an unfinished nominations backfill therefore fills at deploy time without a
manual command (nominations in bounded batches; `bootstrap` drains fully).
Sources that ended `partial` or `error` stay eligible and run again on the next
start; the scheduler keeps every source current after that. A worker with
`SCHEDULER_ENABLED=false` (the test environment) skips this pass, so run
`bootstrap` there manually.

To fill a new or lagging environment completely in one pass, run the bootstrap
once in the worker:

```sh
docker compose exec worker python -m app.pipelines.refresh bootstrap
```

It runs every source in registry order (members first; the complete bill list
before the bill backfill) and drains the nominations backlog to zero, waiting
out the Congress.gov request budget instead of stopping. It is idempotent, can
take hours on an empty database, and exits non-zero if any source failed.

For the development resource, a "not yet loaded" FEC candidate or election
calendar card means that no successful refresh is recorded; it does not by
itself prove a credential problem. Both sources use the development worker's
`FEC_API_KEY` and the configured `FEC_CYCLE`. After the updated code and
migrations are deployed, request both **inside the development worker
terminal**, not on the static checkout:

```sh
python -m app.pipelines.refresh election_candidates election_calendar
```

Each source is attempted even if the other fails; the command exits nonzero if
either did not succeed. When scheduling is enabled, the corresponding daily
jobs run at 10:00 and 11:00 UTC. Check `/status` for an updated last-success
time and the Elections page for the expected cycle and records. An older
restored status does not establish that the current key works. If a run fails
or is skipped, inspect the development worker's operator-only logs and run
history, keep credentials private, and wait for an overlapping job or quota
window rather than bypassing a lock or changing the request budget.

After the candidate-money code is deployed and migrations `0018` and `0019`
have completed, the new unkeyed bulk source can be loaded in the same worker
with:

```sh
python -m app.pipelines.refresh money_totals
```

It still shares the application's FEC request budget. Its daily job runs at
12:00 UTC when scheduling is enabled. Confirm a new successful
`fec_candidate_totals` run, `/status`, and `/money`; an unavailable cycle is
not a zero-dollar cycle. Do not infer the development scheduler's current
setting from these documented defaults.

For the first Campaign Money reconciliation check, run this in the deployed
**development worker**, after a successful `money_totals` refresh:

```sh
python -m app.verify_campaign_money H8NY15148 --cycle 2026
```

The command downloads the two public FEC archives using the shared FEC budget.
It does not replace staging or write campaign-finance records. It compares all
stored candidate fields and that candidate's committee linkages on one database
snapshot; success prints the verified row, links, and source hashes. On failure,
the error distinguishes missing or inconsistent data from archives that have
changed since the refresh. If the hashes differ, do not compare the amounts
across versions; use the next successful refresh and check again. In dev, confirm
the reported revision, date, exact amounts and linkage IDs at
`/api/money/candidates/H8NY15148?cycle=2026`, and check the display on
`/money/H8NY15148?cycle=2026`. This verifies one candidate against two files,
not committee-level totals or receipt amendment lineage.

After migration `0020` is deployed, load Accountability in the **development
worker**, not on the static checkout, in this order:

```sh
python -m app.pipelines.refresh legislators_historical
python -m app.pipelines.refresh accountability_intake
python -m app.accountability_report
```

The first command loads the pinned historical legislator reference
(`unitedstates/congress-legislators` `legislators-historical.json`, 32 MiB cap)
used only to resolve GovTrack person IDs to Bioguide IDs for former members.
The second fetches the pinned GovTrack CC0 revision, stores it as an immutable
intake row and reconciles it in one transaction; it refuses to run before the
historical reference exists. Neither request is keyed, crawls linked articles
or spends a Congress/FEC/GovInfo budget. With scheduling enabled, the reference
reloads Mondays at 12:30 UTC and the reconciliation reruns daily at 13:00 UTC.
The report prints counts plus every withheld or status-unspecified record for
operator review; it is console-only and never served.

Check `/api/accountability/coverage`: `loaded` must be `true`, and `published`
plus the four `withheld_*` counts must equal `source_records`; likewise
`baseline + unchanged + corrected + new` (counted per source record). Records
are matched by GovTrack ID only, never by name. A record is withheld when its
person is not exactly one Bioguide ID, when its case identity is ambiguous
(duplicate or split records), when it is new or edited in a later revision
without review, or when listed in the manual withhold list. Withheld text is
never returned. `/accountability` and the member profile read the same
published rows.

The first pinned revision is the reviewed baseline. Advancing the GovTrack pin
requires a code change: review the report, then record links, approvals,
withholds or identity overrides in `backend/app/accountability_review.py`
(each with a short note) so corrected records keep their case IDs; unreviewed
new or edited records stay withheld. A fresh install pinned to a later revision
withholds everything until reviewed. A changed body under a stored revision is
refused, and malformed input fails the refresh with the prior reconciliation
intact. GovTrack is a third-party compilation: investigations, settlements and
resignations do not imply guilt, and `resolved` is not exoneration. One source
record carries no resolved/unresolved tag; it is shown as "Status not stated by
source" rather than guessed.

After migration `0021` is deployed, load the Executive branch in the
**development worker**, not on the static checkout:

```sh
python -m app.pipelines.refresh agencies federal_register govinfo_presidential nominations
```

- `agencies` loads USAspending top-tier agencies and their budgetary
  resources (unkeyed, no shared budget). Weekly, Sundays.
- `federal_register` loads presidential documents since 2021-01-20 and final
  and proposed rules since 2025-01-01 (unkeyed). The first run backfills month
  by month; afterwards it re-sweeps recent months daily and everything weekly.
- `govinfo_presidential` lists the Compilation of Presidential Documents. It
  needs `GOVINFO_API_KEY` (a free api.data.gov key) in the worker settings and
  spends the shared GovInfo budget. Without the key it records "not configured"
  and the other sources are unaffected. The first run walks the whole
  collection; later runs only fetch packages modified since the checkpoint.
- `nominations` loads civilian nominations for `CONGRESS_NUMBER` with
  `CONGRESS_GOV_API_KEY`. Each detail batch covers at most
  `NOMINATIONS_DETAIL_PER_RUN` (default 150) changed nominations, and one run
  repeats batches while a backlog remains, up to
  `NOMINATIONS_MAX_BATCHES_PER_RUN` (default 4) or until the request budget is
  spent. A fresh database catches up within a few runs (or at once with the
  `bootstrap` command); `/api/executive/overview` reports the remaining backlog
  and the summary figures say "still syncing" until it reaches 0. Stored
  nominations that the complete civilian list no longer names (for example, a
  parent later split into partitions) are removed.

Federal Register agencies are linked to USAspending agencies only through the
reviewed crosswalk in `backend/app/executive_review.py`, never by name. Check
`/executive` and its sources panel, `/status`, and one agency, document and
nomination detail page. Agency leadership is intentionally not loaded.

After migration `0022` is deployed, load the Judicial branch in the
**development worker**:

```sh
python -m app.pipelines.refresh judges judicial_vacancies court_opinions supreme_court
```

- `judges` loads the FJC Biographical Directory's judge and service exports
  (unkeyed). Gender and race/ethnicity columns are never read. Daily.
- `judicial_vacancies` loads the U.S. Courts current, future, emergency and
  confirmation listings (unkeyed). Daily; a listing older than 45 days is shown
  as out of date.
- `court_opinions` lists GovInfo United States Courts Opinions packages. It
  needs `GOVINFO_API_KEY` and spends the shared GovInfo budget. The first run
  looks back 30 days; later runs resume from the checkpoint, and opinions older
  than 120 days are pruned. Every 6 hours.
- `supreme_court` loads slip opinions for the current and previous October
  Terms (unkeyed), at 03:35, 11:35 and 19:35 UTC.

Courts are linked only through the reviewed registry in
`backend/app/judicial_review.py`; the `/judicial` overview counts sitting
services whose court is not linked, and that count should be zero. Judicial
nominations come from the existing `nominations` source. To review candidate
nomination-to-judge links, run `python -m app.judicial_report` and record any
approved link in `JUDICIAL_NOMINATION_LINKS`; nothing is linked automatically.

PostgreSQL records each outbound attempt in a rolling 60-minute window, before
HTTP starts. The API and worker keep separate shares: `API_*` and `WORKER_*`
prefixed `CONGRESS_REQUESTS_PER_HOUR` (defaults 1000 / 3500),
`FEC_REQUESTS_PER_HOUR` (250 / 650) and `GOVINFO_REQUESTS_PER_HOUR`
(500 / 100). `TOTAL_*` sets the source-wide ceiling (4500 / 900 / 600).
Keep each API/worker pair's sum at or below its total and keep the total
identical across all processes. A process share above the total fails settings
validation. Compose fixes `UPSTREAM_BUDGET_SCOPE` to `api` or `worker`;
manual commands in the worker share the worker allocation, not a new budget.
Do not override that scope or raise limits in a manual command.

Reservations survive restart, failure and cancellation; retries and each
allowed bill-text redirect spend another reservation. JSON API redirects are
refused rather than making uncounted requests. Expired reservations are pruned
on the next admission for that source. Database errors or a missing ledger
fail closed, with an explicit 503/Retry-After for public upstream-dependent
requests; there is no memory-only fallback. Concurrency limits remain local
to each process. This ledger coordinates one database, not multiple deployment
resources: dev and production still need separate source credentials.
The deployment Compose file does not read the unprefixed share variables;
remove any that are still set in the deployment settings.

**First shared-budget rollout (migration 0015):** stop the old API and worker
containers before applying this migration; do not use overlapping/rolling
old and new versions. Old versions do not participate in the ledger.
The migration starts an automatic, one-time **60-minute hold** on Congress,
FEC and GovInfo requests because the old counters cannot be recovered.
Database-backed pages and readiness stay available; features needing a new
upstream request return 503 with Retry-After. Affected refreshes record their
normal error/partial outcome and may alert during the hold. Do not retry them
repeatedly or edit the ledger to bypass it. Afterward, confirm a successful
refresh and a new source-run row before releasing the change to production.
Ordinary redeploys do not restart the hold or clear usage.

The test environment is a **separate deployment resource** seeded from a
production database snapshot, with its own log volume and credentials,
`SCHEDULER_ENABLED=false`, and Cloudflare Access restricting `dev.govmap.us`
to approved identities. The old dev resource remains stopped for recovery.
A production snapshot may contain sensitive operational data; review and
sanitize it as appropriate before allowing wider test access.

The following are safeguards for any future replacement or reseeding. Do not
repeat a restore into the existing environment without verifying backups and
approving the target and data replacement:

1. Prepare the intended `dev` release without rewriting existing history.
   Require green CI on that exact commit before deployment.
2. Verify server capacity before building another stack. Stop the old dev
   resource, but retain its database/log volumes for recovery. Never stop or
   edit production as part of this setup.
3. Configure the Access application and an allow policy before publishing
   the hostname. Do not add a public bypass policy.
4. Create the replacement resource with separate volumes, network, database
   password and the dev tunnel token. Keep auto-deploy off and Domains empty.
   Disable attachment to predefined/shared networks on both resources. Generic
   service aliases such as `postgres`, `backend` and `frontend` must resolve
   only within the intended resource's private network. The stack's own tunnel
   connector does not need a shared deployment-proxy network.
5. With the new test backend stopped, restore a trusted snapshot into the
   new resource's database only. Verify revision and counts before starting
   the test backend. Never restore production logs or environment secrets.
   Record the snapshot timestamp; its copied `pipeline_status` rows describe
   production history, not jobs executed in test.
6. Publish only `dev.govmap.us` through `govmap-dev`, with the old dev
   connector stopped. Verify the DNS tunnel target, Access challenge/denial when
   signed out, authorized browser/API access, an idle worker (scheduled
   refreshes disabled) and absence of test writes/jobs against production.

After a manual deployment, check the internal backend health and
database revision, then the public frontend and `/api/summary`, then that the
worker is healthy and logged its scheduler start (production) or idle message
(test). HTTP 200 on
the frontend does not establish pipeline health. Query `pipeline_status`
for `source`, `status`, `last_run`, `last_success` and `record_count`; do not
publish its raw `detail` field or application logs. Confirm timestamps
advance after the new instance starts. Record counts describe the latest
run, not necessarily the total rows in an entity table.

`pipeline_status` keeps only each source's latest outcome. Every refresh
attempt, including `partial`, `skipped` and `abandoned` ones a later success
would hide, stays in `source_runs` for 400 days. Read it with SQL or, with
`INTERNAL_USER` / `INTERNAL_PASSWORD` configured, `GET /internal/source-runs`
on the private backend: newest first, filtered by `source` and `outcome`,
`limit` up to 500 (default 100), and `before_id` set to the smallest `id` of
the previous page to page back. Its `detail` has credentials removed but is
still operator-only.

### Persistent state and secrets

When diagnosing database authentication, test from a client container against
the intended database's network endpoint. PostgreSQL may trust localhost
connections; a successful localhost login does not then validate a password.
If a shared service alias reaches a different database, correct resource
network isolation before resetting credentials. Use a verified private IP
only as a temporary diagnostic, never as persistent application configuration.

Production secrets are configured on the deployment platform, not committed to the repository.
Keep a protected recovery copy of the environment configuration and required
decryption credentials separately from the server. Restoring environment
variables or reconnecting a tunnel does not restore database or log contents.

Postgres persists in the resource's `postgres-data` volume. API, refresh-worker
and bug-report logs persist in its `govmap-logs` volume and may contain private
information. The worker's latest source snapshots persist in `worker-staging`;
each refresh rewrites them, so they are not backed up. Do not copy production
logs or secrets into a test environment.

Use consistent logical Postgres dumps and separate log archives, keep
off-server copies encrypted, verify transferred checksums, and test restoration
into a newly created, network-isolated PostgreSQL target without replacing
the live database. Protect local plaintext and remove temporary copies and the target after
successful verification.
Keep backup passphrases or private identities separately and recoverably.
`/tank` or another filesystem on the same host is not an off-server backup.

The production Compose stack now has opt-in configuration for a daily logical
database dump and a local pgBackRest repository for WAL archiving, daily full
backups and seven-day point-in-time recovery. Duplicati remains the only
off-site copier: one job sends both `backups` and `pgbackrest` to its first
destination and copies them to each additional destination. Configure
encryption for off-server copies. The configuration is enabled in dev and,
since release `03929f9`, in production. Isolated LSN- and clock-time-targeted
restores and a logical-bundle restore have succeeded in dev. Their source
destinations were not identified.
Separate destination drills are explicitly deferred, not a feature-readiness
gate. An application-row recovery drill (restore to a recorded point between
two committed changes) passed in dev on 2026-11-12 UTC, followed by an
operator-controlled host reboot and unattended scheduled operation. The
foundation closeout is complete with named follow-ups.

GovMap prepares the two local backup sources; the deployment operator owns
external copying, encryption and recovery access. New logical bundles include
checksummed non-secret deployment templates, backup settings and source
provenance. Secrets and other deployment overrides remain in the operator's
vault. Neither source is a raw mirror of running PostgreSQL files.
The earlier host timer, script and environment file have been
removed. A container bundle retrieved from off-site passed checksum,
required-file and isolated PostgreSQL restore checks on 2026-11-11 UTC, at
revision `0013`; that historical drill did not test pgBackRest. The heartbeat
ping, an earlier email test notification, and an operator-triggered failure
alert were verified. A missed-interval transition was not separately rehearsed;
the successful failure-email test must not be described as that test.
Closeout evidence and reopening conditions are tracked in [CODE-MANIFEST.md](CODE-MANIFEST.md).
Keep the old local bundle until replacement copies and earlier-version
retention satisfy the removal gates in the provider-neutral
[backup service guide](docs/backup-service.md), which covers operation and
safe restore rehearsals without private host details.

### Migration and recovery verification: 2026-11-09

- Restored the old VM's final custom-format dump into a separate database
  on the deployment platform and compared revision and table counts before the
  production cutover. The migrated snapshot had revision `0013`, 539 members, 19,489
  bills, 283 votes and 46,012 ZIP-to-district rows.
- Archived the old application and bug-report logs separately and verified
  the transferred archive's checksum; the archive was not merged into the
  live production log volume.
- Recreated `govmap-prod` and corrected the root hostname's stale DNS
  target. The new tunnel was healthy with one connector. The public home
  page and `/api/summary` returned 200; `/health` on the frontend returned
  404. That 404 is a routing check, not by itself proof of network isolation.
- Verified production credentials were present without displaying values.
  The manual HUD refresh succeeded with 46,012 rows. After the pre-promotion
  redeploy, bills recorded `ok` at 13:04 UTC (250 records), votes recorded
  `ok` at 13:01 UTC (200 records), and backfill recorded `ok` at 13:15 UTC.
  All 19,489 bills had a non-null enrichment timestamp, explaining the
  backfill's zero work.
- Created an age-encrypted production backup, decrypted it to a private
  scratch file and restored it into a scratch database. Restore exited
  zero; verified revision `0013`, 539 members, 19,489 bills and 46,012 ZIP
  rows. The operator subsequently confirmed backup safety. Verify
  off-server copy checksums and retain the decryption credentials separately.
- Senate endpoint probes returned 403, while the subsequent application
  refresh recorded `ok`. The blocking cause is unknown; neither observation
  establishes a permanent site-wide access policy or a permanent recovery.
  Future Voteview fallback runs remain degraded (`partial`), with fallback
  attribution and no advance to the official `last_success`.
- Restored a production snapshot into the separate test database and verified
  revision `0013`, 539 members, 19,489 bills and 46,012 ZIP rows before
  starting the test backend. Its scheduler-disabled log appeared, and an
  internal frontend `/api/summary` request returned 200. Signed-out requests
  to the test site and API redirected to Cloudflare Access; the operator
  confirmed authorized access and the displayed data.
- After the subsequent production deployment, the backend started at
  21:42:09 UTC and logged `scheduler started with 8 job(s)` at 21:42:11 UTC.
  `SCHEDULER_ENABLED=true` was present in the running container. Scheduler
  startup alone does not establish that each refresh has completed.
- GitHub reports the legacy Deploy workflow disabled and Lint active. The
  operator reported the old VM shut down and no legacy agents running.

On 2026-11-10, the operator matched production's deployment SHA
`1e6867429226f395c31eaee369ef64314977cee5` to successful
[CI run 42958859237](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42958859237).
The test resource uses the PaaS Compose file with scheduled refreshes and
backups disabled; the retired VM runner was removed from GitHub.
Source, Turnstile and notification credential rotations were confirmed.
Production's database role password and deployment settings were rotated
together, followed by successful TCP authentication, application checks and
a fresh backup-client connection. Dev uses a separate rotated database password.

**Operational follow-ups:** confirm source status and freshness after backend
restarts, including the daily jobs, and finish the named closeout follow-ups
in [CODE-MANIFEST.md](CODE-MANIFEST.md): Duplicati UI lockdown, production's
`pgbackrest` folder in Duplicati, and the first production logical-backup
heartbeat. Separate destination restores are deferred. A previous `ok` row
restored from an older database does not verify a job on the new server.
`partial` is degraded, not an unconditional success.

Keep the old VM powered off to avoid duplicate jobs, and confirm any other
required workloads before starting or deleting it. Observe production for at
least a week with the VM off, retain it powered off for 30 days before
deletion, and retain independent backups after deleting its disks and
snapshots. Shutdown and deletion are separate operator-approved steps.
Rotate credentials carried over from the old VM without waiting for the
retention period to end; retaining its disks does not require keeping its
credentials valid.

### Legacy VM tooling

[docker-compose.yml](docker-compose.yml) and `scripts/deploy.sh` remain
legacy VM tooling, not the current deployment path. The script syncs
`origin/main`, builds services, runs migrations and refreshes core data with
a bounded timeout. Do not run it on the production server or use it as a
restore shortcut. A production redeploy migrates in the backend and starts
the scheduler in the worker; neither executes that script's deploy-time
refresh. The legacy compose has no worker: its backend still runs the
scheduler in-process; its `shared` budget scope coordinates the backend and
manual commands against the same source-wide totals.

### Credential rotation and Group 0 release gates

Keep production and test credentials separate. Inventory credential names and
whether they were carried over from the old VM; never paste their values into
issues, logs or chat. Rotate one credential at a time, update the protected
vault and the affected deployment settings, and verify its consumer before
revoking the old credential when the provider permits overlap.

- Source keys: `CONGRESS_GOV_API_KEY`, `FEC_API_KEY`, `GOVINFO_API_KEY` and `HUD_API_TOKEN`.
  Verify an authenticated source refresh after redeploy; an older successful
  database status is not evidence that the replacement key works.
- Internal operations: rotate `INTERNAL_USER` / `INTERNAL_PASSWORD` together
  and update authorized operator clients. Leave both unset if unused.
- Turnstile: coordinate the backend secret with the frontend site key and
  rebuild when the site key changes. Verify an actual report submission.
- Tunnel: rotate only the intended environment's token, redeploy its
  connector and verify public routing. Provider rotation may invalidate the
  old token immediately; plan recovery before starting.
- PostgreSQL: updating `POSTGRES_PASSWORD` does not alter the role password
  in an initialized volume. Use a supervised database password change and
  coordinate the backend, backup service and vault. Expect a maintenance
  window; do not delete the volume or put passwords in command arguments.
- Notification and backup credentials: rotate any inherited webhook tokens,
  storage credentials and administrative access separately. Preserve recovery
  access to earlier encrypted backups; do not discard their decryption keys.

Release gates are green CI for the exact promoted commit, that SHA in the
production deployment record, the correct Compose path in both environments,
and `SCHEDULER_ENABLED=false` / `BACKUP_ENABLED=false` in test. The legacy
GitHub Deploy workflow must remain disabled and the retired VM runner must
not accept jobs. Keep the old VM powered off through the 30-day retention
period following the 2026-11-09 cutover (until at least 2026-12-09), then
delete it only with operator approval and independent recovery materials.

### Application health and release identification

The backend's `/health` is a liveness check: it reports whether the API can
respond, even if the database is unavailable. Its `/ready` performs a read-only,
three-second-bounded ORM query against the pipeline status table. It returns
200 only when that query succeeds; missing schema, authentication, connection
and timeout failures return 503 without database details. An empty status table
is valid. Readiness does not certify the contents of every table, source
freshness, scheduler progress, backups or notification delivery.

The public frontend `/health` makes an uncached, five-second-bounded request
to backend readiness. It returns 503 for an unavailable backend, invalid
response or different known frontend/backend commits. Responses contain only
status and build commit identifiers, never database records or credentials.
All health responses use `Cache-Control: no-store`; exclude `/health` from any
custom edge rule that forces caching. Existing `/api/*` routing is unchanged.

Both Compose files define backend and frontend container health checks every
30 seconds, with three failed checks required after a 120-second startup grace
period. These report health to the deployment platform; Docker's
`restart: unless-stopped` does not restart a process merely because its health
check fails. No auto-healing service is installed. Keep the tunnel route pointed
at the frontend and do not publish the backend or database to monitor them.

Images record `SOURCE_COMMIT` at build time as `APP_COMMIT_SHA`. Enable the
deployment platform's source-commit availability during builds for both
environments, then rebuild. Do not enter a fixed SHA that becomes stale on
the next deployment. A build with no supplied commit reports `null`, not a
fabricated release identifier; it may still be ready. For manual Compose
builds, supply `SOURCE_COMMIT` as the exact full Git SHA being built.
Compare both identifiers in `https://govmap.us/health` with the successful
deployment and CI commit. The stamp is deployment evidence, not cryptographic
image attestation.

Deploy to test first with scheduled refreshes and backups disabled. Confirm
frontend and backend containers become healthy, `/health` returns 200 with
matching commit identifiers, and normal data pages still work. In isolated
test only, stop the backend in the deployment UI and confirm the frontend
health route returns 503; restore it and require recovery to 200. Do not
interrupt production to rehearse failures. Test site access controls still
apply to `/health`. Promote only after CI and test checks pass; after promotion
repeat the healthy checks in production. Roll back by deploying the previous
CI-tested commit; these changes need no schema migration.

Group 1's additional external uptime service, stale-pipeline alerts, webhook
work and disk-space thresholds are explicitly on hold at the operator's
request. The existing backup heartbeat remains in use; application health
checks neither send its ping nor establish backup success.

### Request, browser and disclosure hardening

- **Browser headers.** Every frontend response sends `nosniff`,
  `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`
  with `Content-Security-Policy: frame-ancestors 'none'`, a
  `Permissions-Policy` denying camera, microphone, geolocation, payment and
  USB, and one-year HSTS without `includeSubDomains` or `preload` (those bind
  every subdomain and need a separate decision). `X-Powered-By` is not sent.
  A script/style CSP is deferred: it needs per-request nonces plus Turnstile
  allowances. If a Cloudflare rule also sets these headers, keep the values
  identical rather than sending conflicting duplicates.
- **API schema.** `/docs`, `/redoc` and `/openapi.json` are off unless
  `API_DOCS_ENABLED=true`. Internal routes are never listed in the schema and
  require `INTERNAL_USER` / `INTERNAL_PASSWORD`; with either unset they
  refuse every request.
- **Reports.** With `TURNSTILE_SECRET_KEY` set, a token solved on a hostname
  outside `CORS_ORIGINS` is rejected, so each environment's `CORS_ORIGINS`
  must list its public hostname (already required for report submission).
  Cloudflare's documented dummy test secrets skip only the hostname check.
- **Outbound links and fetches.** Links from source data render only as
  absolute `http(s)` URLs. In-app bill text is fetched only over HTTPS from
  `congress.gov`/`govinfo.gov`, re-checking every redirect, and is truncated
  at 16 MB.
- **security.txt.** [docs/security.txt](docs/security.txt) is prepared for
  publication through Cloudflare at `https://govmap.us/.well-known/security.txt` (Security →
  Settings → Web application exploits → Security.txt). Its reporting link
  needs GitHub private vulnerability reporting enabled, and its email contact
  must be monitored. Verify the public response after publishing. Renew it before its
  `Expires` date; an expired file tells researchers to ignore it.

## Documentation

Core project documents:

- **README.md** (this file) — what GovMap is.
- **[CODE-MANIFEST.md](CODE-MANIFEST.md)** — what's been built, in what order, and what's next.
- **[AGENTS.md](AGENTS.md)** — the rules coding agents (human or AI) follow when working in this repo.
- **[Platform roadmap](docs/platform-roadmap.md)** — proposed engineering and
  source-coverage milestones; planning targets are not deployed capabilities.
- **[Source and coverage register](docs/source-coverage-register.md)** — current
  acquisition limits, endpoint-family decisions and gates for expanding existing access.

## License

GPLv3 — see [LICENSE](LICENSE). GovMap is a nonprofit, nonpartisan civic tool supported by donations and grants, not advertising or political funding.
