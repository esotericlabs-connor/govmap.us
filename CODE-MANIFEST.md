# CODE-MANIFEST.md

What's been built, in what order, and what's next. This is a living log — add an entry every time a meaningful piece of the build lands. For what GovMap is, see [README.md](README.md). For how it gets built, see [AGENTS.md](AGENTS.md).

## Build log

**Step 7a — Nominations parity: backlog catch-up at deploy, delisted rows removed, partial totals labeled (awaiting CI/dev validation)**
- Why: production reported 559 nominations (328 confirmed) and dev reported
  857 (519 confirmed). Production's public overview reported a nominations
  backlog of 445, so it had loaded only part of about 1,000 listed civilian
  nominations. Production still runs `main`, which fetches one 150-nomination
  batch per six-hour run. The `dev` release added multi-batch runs and the
  one-time `bootstrap`; dev's scheduled refreshes are disabled, so its count
  reflects only the manual runs made there. Both totals were partial and were
  displayed as if complete.
- **Deploy-time catch-up.** The worker's startup pass
  (`catch_up_at_startup`, formerly `catch_up_never_succeeded`) also runs
  nominations whenever a backlog remains. Previously, an earlier successful run
  excluded it. The startup pass uses the bounded batches
  (`NOMINATIONS_MAX_BATCHES_PER_RUN`), so a start never holds the shared
  Congress.gov budget for hours. Only the explicit `bootstrap` drains without
  limit.
- **Delisted rows.** The staged snapshot now carries every civilian citation in
  the complete list (`listed_citations`). The loader deletes stored nominations
  for that Congress that the list no longer names, such as a parent record
  later split into partitions. Their positions and actions cascade. An empty
  list, or a staging file from before this change, never prunes. No migration.
- **Labeling.** The home-page and Executive-branch nomination figures add
  "N still syncing" while the backlog is non-zero.
- Parity requires merging the `dev` release to `main` and redeploying, then
  running `bootstrap` once in each environment. Dev must run it manually
  because its scheduler is off. Compare `nominations_backlog` (0 in both) and
  the totals afterward. No local execution, commits or deployment were
  performed.

**Image security updates (awaiting CI validation)**
- The image scan found CVE-2026-140044 in BusyBox packages inherited by the
  backup and PostgreSQL images. Their Alpine package floors now require the
  fixed BusyBox, `busybox-binsh` and `ssl_client` revisions for each release.
- The frontend upgrades Debian `libzstd1` for CVE-2026-124851 and fails its
  build if the fixed package is unavailable. The backend now uses a pinned
  Red Hat Python 3.13 image whose CPython package includes vendor security
  backports. Its dependency and runtime stages use the same interpreter;
  startup runs migrations before replacing itself with the API, and the worker
  still overrides startup. The shell-free runtime keeps uid/gid `1000:1000` for
  existing volumes; confirm their actual ownership before deploying.
- Both PostgreSQL deployment variants now share the patched base. The legacy
  image keeps the official entrypoint and needs no pgBackRest repository. CI
  boots it for backend tests and migrations, boots the pgBackRest variant for
  the API/worker smoke check, and scans both variants.
- The vendor's image report lists additional findings, including Expat,
  libuuid, a bundled `python-pip-wheel`, and CPython CVE-2025-12781. Red Hat
  identifies the Expat package in the pinned image as fixed by
  [RHSA-2026:106940](https://access.redhat.com/errata/RHSA-2026:106940) and
  marks the CPython finding as will-not-fix. Installed pip is removed, but the
  bundled wheel can still bootstrap it. CI reports all backend findings in
  addition to the unchanged high/critical fixed-vulnerability gate; review
  that output and validate the images and volume ownership before deployment.

**Step 7 — Dev/prod data parity: complete bill list, complete roll calls, nomination catch-up, deploy-time fill (awaiting CI/dev validation)**
- Why: two environments running the same code reported different counts
  (measures, roll calls, nominations) because each count depended on when its
  database was created and how many bounded runs it had seen. Every fix below
  makes the stored data converge on the publisher's, regardless of database age.
- **Measures.** The bills table held the union of the sponsored-legislation
  index (current members only) and the newest-updated enriched bills, so a bill
  whose sponsor had left office appeared only if it happened to be updated
  recently. New source `congress_bill_index` (pipeline
  `app/pipelines/congress_bill_index.py`, normalizer
  `app/normalize/bill_index.py`, refresher `bill_index`, daily 04:05 UTC) pulls
  the complete `GET /bill/{congress}` list (one call per 250 bills) and upserts
  index rows through the sponsored-legislation upsert, so it never overwrites
  enriched detail. Offset pages can shift during the crawl, so the leading pages
  are re-read until they reach bills updated before the crawl began; a run that
  still holds fewer unique bills than the list reports is recorded `partial`.
  No migration: the rows fit the existing `bills` columns.
- **Roll calls.** Each chamber pulled only the newest `VOTES_LIMIT`, so
  coverage of the session depended on how long the database had been running.
  The House Clerk, Senate LIS and Voteview pulls now fetch every roll call of
  the configured session that is not yet stored (`known_vote_numbers`), plus
  the newest `VOTES_LIMIT` re-pulled for corrections.
- **Nominations.** Detail was fetched for 150 changed nominations per 6-hour
  run, and a run that hit the Congress.gov budget mid-batch kept nothing. One
  refresh now repeats batches while a backlog remains, up to
  `NOMINATIONS_MAX_BATCHES_PER_RUN` (default 4, in both PaaS services and the
  legacy compose), loading each batch before the next. A budget stop after a
  loaded batch ends the run normally; the backlog continues next run.
- **Deploy-time fill.** The worker, once its schedule starts, runs every source
  that has never completed a fully successful run (trigger `startup`), so a new
  database or a newly added source (such as the bill list) fills without a
  manual command. `python -m app.pipelines.refresh bootstrap` is the one-time
  complete fill: every source in registry order, with nominations drained to
  an empty backlog, waiting out the request budget (one wait capped at an hour,
  six consecutive waits without progress at most).
- **Elections & accountability card.** No code change: the panel renders
  unconditionally on the home page, so an environment without it is serving a
  frontend build older than Step 6. Redeploy it from the current release and
  compare the `/health` commit SHAs of both services.
- Tests cover the roll-call selection, the bill-list crawl and catch-up, the
  nomination batch loop and budget handling, the bootstrap and startup
  selection, and the worker cancelling its catch-up on shutdown.
  No local execution, commits or deployment were performed.

**Step 6 — Federal closeout: integration and gap register (awaiting CI/dev validation)**
- No new sources. Every federal section is reachable from each entry point:
  the footer gains a "Government" column (Executive, Judicial, Elections,
  Campaign money, Accountability), and the home page gains an "Elections &
  accountability" panel. That panel shows three figures from existing
  endpoints: FEC candidates in the catalog, candidates with finance summaries,
  and published accountability records. Each is fetched fail-soft and labeled
  with its source; they are never combined, because they count different
  things.
- Cross-links: a member's campaign-finance card links to that candidate on
  Campaign money, and Senate nominations and judicial nominations link to each
  other (judicial nominations are a filtered view of the same Congress.gov
  records).
- The About page now credits GovTrack.us and the congress-legislators
  historical file. The privacy page no longer calls every source "official",
  and it notes that FEC filings name private contributors.
- The README scope table now describes what actually ships (lobbying, Cabinet
  and agency heads were listed but never built), and the full bill pipeline is
  marked unbuilt.
- `/status` already registers all 21 refreshers; no change needed.
- The [federal gap register](docs/platform-roadmap.md#federal-closeout-and-gap-register)
  records what each section still lacks and what unblocks it. The main items:
  - election results and the Congress transition;
  - FEC receipts, geography and independent spending, blocked by the OpenFEC
    rate limit;
  - agency leadership;
  - non-Article III judges and opinion text;
  - evidenced cross-branch relationships.
  No local execution, commits or deployment were performed.

**Step 5 — Judicial branch: judges, courts, vacancies, opinions (awaiting CI/dev validation)**
- Four new sources, each with a pipeline, normalizer and tracked refresh:
  the Federal Judicial Center Biographical Directory (`judges`, daily, two
  CSV exports replaced as a validated whole), U.S. Courts vacancy listings
  (`judicial_vacancies`, daily: current, future, emergency and confirmation
  listings, each kept as its own report), GovInfo United States Courts Opinions
  (`court_opinions`, every 6 hours, incremental by last-modified day slices from
  a checkpoint, needs `GOVINFO_API_KEY`) and Supreme Court slip opinions
  (`supreme_court`, 03:35/11:35/19:35 UTC, current and previous October Term).
  Migration `0022` adds their tables.
- Judges are keyed by FJC `nid`; services by `nid` + sequence. Courts come
  from the reviewed registry in `app/judicial_review.py`, and FJC court names,
  vacancy rows and GovInfo court codes join to it only through that registry,
  never by fuzzy name. Gender and race/ethnicity columns are never read.
  Party is the appointing president's, as FJC publishes it.
- Vacancies are never derived from FJC service end dates; they are what U.S.
  Courts publishes, with its "as of" date, and a listing older than 45 days is
  flagged as stale. Each listing's row count must equal its published total.
- Judicial nominations reuse the Congress.gov `nominations` table, filtered to
  organization "The Judiciary"; a nominee links to an FJC judge only through
  `JUDICIAL_NOMINATION_LINKS`.
- Court opinions are package metadata only, linked to GovInfo, and pruned to a
  rolling 120-day window by GovInfo last-modified time. Slip opinions keep what
  the Court publishes, including the holding text attached to the PDF link,
  shown verbatim and attributed. No legal summaries, no opinion text and no
  PACER.
- `/api/judicial/*` serves the overview, judges, courts, vacancies,
  nominations, opinions (with daily trends) and the Supreme Court. The
  `/judicial` workspace is Live under its own "Federal courts" menu group, and
  the home page shows a live Judicial panel. `python -m app.judicial_report`
  prints candidate nomination-to-judge links for review into the manifest; it
  never links anything itself. Sitting services whose court is not linked are
  counted on the overview, and that count must be zero.
- Named gaps: magistrate and bankruptcy judges (not in the FJC directory),
  authorized judgeship counts, opinion text and granules, and judges for the territorial courts of Guam, the Northern Mariana Islands
  and the Virgin Islands (not Article III). No local execution, staging,
  commits or deployment were performed.

**Step 4 — Executive branch: agencies, documents, nominations (awaiting CI/dev validation)**
- Four new sources, each with a pipeline, normalizer and tracked refresh:
  USAspending top-tier agencies and budgets (`agencies`, weekly), the Federal
  Register (`federal_register`, daily, with a weekly full sweep), the GovInfo
  Compilation of Presidential Documents (`govinfo_presidential`, daily,
  incremental from a `lastModified` checkpoint, needs `GOVINFO_API_KEY`) and
  Congress.gov civilian nominations (`nominations`, every 6 hours, bounded by
  `NOMINATIONS_DETAIL_PER_RUN`). Migration `0021` adds their tables.
- Agencies are keyed by USAspending's toptier code (3-digit CGAC, or 4-digit
  FREC where agencies share a CGAC). Federal Register agencies link to them
  only through the reviewed crosswalk in `app/executive_review.py`; unlinked
  agencies are shown without a budget rather than matched by name.
- Federal Register coverage: presidential documents since 2021-01-20, final and
  proposed rules since 2025-01-01; notices are not collected. Corrections link
  to the document they correct. Nomination status is derived only from
  recorded actions; military nominations are skipped.
- `/api/executive/*` serves the overview, agencies, documents, nominations and
  compilation. The `/executive` workspace (agency directory and detail,
  documents, nominations, compilation) is Live, with its own menu group, and
  the home page shows a live Executive panel.
- Agency leadership (X5) is deferred and shown as a named gap: no official
  machine-readable roster of agency heads exists. No local execution, staging,
  commits or deployment were performed.

**Step 3 — Accountability cases, identities and dashboard (awaiting CI/dev validation)**
- A pinned `legislators-historical.json` reference resolves GovTrack person
  IDs for former members to Bioguide IDs (exact ID match only; manual overrides
  require a documented note). Accountability reconciliation refuses to run
  until it is loaded.
- Records get stable case IDs from a content fingerprint: the first pin is the
  reviewed baseline, and later revisions keep IDs only for identical records or
  reviewed manifest links in `app/accountability_review.py`. Duplicate, split,
  unreviewed, unmatched and manually withheld records are counted but never
  served. `python -m app.accountability_report` lists them for operators.
- Migration `0020` adds the intake, identity and case tables.
  `/api/accountability/cases` (filters by member, topic, outcome, status and
  year), `/coverage` and a member-profile block serve published records only.
  The `/accountability` dashboard and the profile section show source text,
  consequence timelines and the no-guilt caveat. The section is now Live.
- A record with no resolved/unresolved tag is published as "status not stated
  by source" instead of guessing. Dev confirmation of coverage sums remains
  open. No local execution, staging, commits or deployment were performed.

**Step 3 — Accountability intake foundation (superseded by the entry above)**
- Added a bounded, pinned GovTrack CC0 source intake and private revision
  snapshot storage. Exact GovTrack-to-Bioguide matches are distinguished from
  unmapped and ambiguous IDs; no names are matched and no historical roster
  records are invented. The source has no durable case ID, so no allegations
  are published and the Accountability section remains Planned.
- Consequence dates preserve year/month/day precision with explicit calendar
  bounds. Existing exact-date normalization remains compatible; numeric
  month/day/year parsing requires an explicit reviewed-source option.
- A metadata-only coverage endpoint distinguishes unloaded intake from zero
  records. Refreshes are tracked, run off the deploy hot path, and recheck a
  fixed revision daily rather than asserting current news coverage.
- Stable case mapping, correction/removal review, historical identity
  reconciliation, and public case views remain open. Campaign Money's
  remaining completion gates are not closed by moving to Step 3.
- CI fixtures cover malformed snapshots, precision, replay, identity ambiguity,
  failed writes and withholding private narratives. No local execution,
  staging, commits, pushes or deployment were performed.

**2026-11-30 — Frontend dependency audit remediation (awaiting CI)**
- [Dev CI run 46579027390](https://github.com/esotericlabs-connor/govmap.us/actions/runs/46579027390)
  passed the frontend unit tests, standalone health check, build, and image
  scan. The frontend dependency audit alone failed.
- Updated ESLint's development-only `cross-spawn` lockfile entry from `7.0.6`
  to `7.1.0`, the first fixed 7.x release for
  [CVE-2026-137199](https://github.com/advisories/GHSA-ghv9-86vm-4v8m).
  The new version fits ESLint's existing range and has the same dependency
  requirements. The full npm audit gate remains unchanged.

**2026-11-30 — Campaign Money candidate reconciliation (awaiting CI/dev validation)**
- A dev-worker command verifies one candidate's stored fields and committee
  linkage against the official FEC archives. It refuses to compare different
  archive hashes, checks loaded snapshot metadata, and reads all selected rows
  consistently without updating finance data or staging. It adds no public
  endpoint, new upstream dataset, or donor-identifying fields.
- Independently spot-checked candidate `H8NY15148` in the public 2026 archives:
  the sampled summary reports $38,029,039.10 in gross receipts through
  2026-10-14, and the sampled linkage file contains one row for that candidate
  (`259739`, principal committee `C00639591`). These values describe that
  downloaded pair only; they are not hard-coded expectations or dev evidence.
- Added PostgreSQL CI cases for exact amounts, version skew, and changed or
  missing linkages. Dev confirmation and the broader Campaign Money gates
  remain open. No local app, tests, builds, or database commands ran.

**2026-11-13 — Theme-aware navigation blade (awaiting CI/dev validation)**
- The navigation blade and its mobile search now follow the app's Light,
  Dark or System setting instead of always using the fixed dark chrome palette.
  Active links, planned items, borders and footer text adapt with the theme;
  the dark blade retains its navy background.
- Added a regression check for the theme-aware drawer and search wiring.
  Local execution remains disabled; CI and visual checks on dev are pending.

**Candidate receipt geography — on-demand FEC aggregate (awaiting CI/dev validation)**
- Candidate finance detail can request FEC Schedule A aggregates grouped by
  contributor-reported state. The view labels itemized-only coverage, excludes
  unitemized amounts, reports source-record counts rather than unique people,
  and does not claim state or district as verified residence.
- This is a one-request, user-triggered adapter over the official FEC endpoint,
  not a persisted dataset or scheduled national pipeline; amounts are parsed
  directly as exact decimals and incomplete or conflicting pages fail visibly.
  It does not retrieve donor identities. Local execution remains disabled;
  CI and development checks are pending.

**2026-11-13 — Candidate identities across finance cycles (awaiting CI/dev validation)**
- Candidate-finance detail now enumerates the current FEC candidate ID and,
  when the Bioguide match is unambiguous, other linked IDs. It links separately
  loaded finance-cycle snapshots. The same snapshot read covers the crosswalk,
  conflict checks and finance coverage. Missing summaries are not zero, and
  crosswalk IDs are not proof of complete history, effective dates or ballot
  status. Candidate totals are never added together.
- Invalid or conflicting crosswalk IDs are withheld and counted; a missing or
  ambiguous profile prevents related-ID matching but still shows loaded cycles
  for the current candidate ID. This uses the existing
  crosswalk and summary data, without a new source, schema migration or
  expansion of individual-contributor data. API and PostgreSQL CI regressions
  cover multiple IDs, loaded and unverified cycles, conflicts and invalid IDs.
  Local execution remains disabled; CI and development checks are pending.

**2026-11-13 — Compact list browsing (awaiting CI/dev validation)**
- Replaced the large Elections and Campaign money filter forms with a compact
  local search/sort bar and collapsed additional filters. Search is debounced;
  select changes apply immediately. Criteria reset pagination without scrolling
  to the page top, and remain in the URL for sharing and history navigation.
  FEC candidate and committee-link pagination explicitly disables route-change
  scroll resets; the selected sort and filters travel with each page.
- Bills and Votes now search and sort the stored dataset before pagination,
  rather than filtering a newest-250 preview. Queries require every literal
  partial word in any order; sorting uses validated, fixed SQLAlchemy columns,
  stable ID tie-breakers and missing-last ordering. Existing API response shapes
  and default ordering remain compatible. Candidate-finance comparison still
  requires the same finance cycle, office and report-through date.
- Shared local controls cover the current member directory, election calendar
  and office groupings, source status, overview meetings, member-profile lists
  (including the map blade), bill actions/cosponsors, roll-call member groups,
  committee rosters/subcommittees/meetings/referrals, and expandable chart data
  tables. Each has local search, applicable sorting, counts and clear controls;
  categorical filters appear where available. Local list state is namespaced
  in the URL without a server navigation; updates retain member-panel Back/close
  ownership and map snapshots while notifying Next's native-history bridge.
  The existing donations ledger keeps
  its in-place loading behavior and adopts compact controls with a clear action.
- Bounded recent/detail subsets remain explicitly labeled as loaded-only;
  searching them does not claim complete source history. Chart-table filtering
  does not alter the chart or its coverage. No new sources, auth or migrations.
- Added CI regressions for unordered search, literal metacharacters, sorting
  before pagination, missing-last ordering, URL validation/state retention and
  FEC scroll flags. No local app, tests or builds were run. CI and development
  checks remain required for keyboard focus, rapid edits, mobile layout,
  pagination scroll and browser Back/Forward.

**2026-11-13 — Shared workspace chrome and universal navigation (awaiting CI/dev validation)**
- The map's congressional legend, chamber diagrams and local/Washington clocks
  now also appear on every data workspace and its record pages, including the
  source-status page. The shared layout reserves space, including mobile safe
  areas; the map retains its fixed viewport and reset behavior. The money
  workspace no longer mounts the informational footer. About, Support,
  Security and Privacy retain their existing branded footers.
- The bar requests the existing summary endpoint on workspace navigation,
  bounds request duration, validates seat counts, cancels obsolete requests
  and offers an explicit unavailable/retry state. Missing data is not zero.
  Informational routes do not mount the bar or make its summary request.
- Universal navigation is grouped by purpose using the shared section registry,
  not release history. Planned sections sit in a collapsed Coming next group;
  active filters such as enacted laws still highlight the right destination.
  A separate header Settings dropdown contains the existing System/Light/Dark
  control, saved home area, clearly marked sign-in availability, problem
  reporting and privacy. No account/authentication backend was added.
- Navigation, the mobile legend and problem reporting use native modal dialogs
  for focus containment, Escape dismissal and return focus. Reporting retains
  the existing endpoint and verification flow; scroll locks are shared with
  other overlays. Navigation/settings close on history navigation.
- Added CI regressions for route coverage/exclusions, navigation grouping,
  query-specific active links and summary validation. Local work remains
  static only; CI and dev checks are required for responsive layouts, modal
  focus, reporting, theme changes and the map's unchanged reset/return behavior.

**2026-11-12 — Candidate profile links and unordered search (awaiting CI/dev validation)**
- Campaign-money lists, comparisons and detail views, plus Elections candidate
  rows, now resolve exact FEC IDs through the existing Bioguide crosswalk.
  One batched lookup considers all stored IDs, including earlier office IDs
  and former members. No name, office, district or finance-cycle inference
  creates a person match. Unknown candidates remain unlinked; conflicting
  crosswalk matches withhold the link and log a warning. A missing Elections
  catalog does not prevent an independently evidenced member link.
- Profile links reuse the existing slide-in member view, retaining the current
  workspace and filters. Candidate finance records remain separate source
  records; their names still link to finance details. No new member records,
  migration or source refresh is required by this change.
- Global member, bill, vote and committee search, plus campaign-money and
  Elections candidate filters, now require each partial word in any order.
  Commas and whitespace separate words; LIKE metacharacters stay escaped and
  bound. Existing result caps, state lookup and compact bill-ID lookup remain;
  exact Bioguide and crosswalk FEC-ID lookup are also supported.
- Added CI regressions for reversed/partial names, literal metacharacters,
  every-word matching, all global entity groups, historical-office IDs,
  former members, conflicting matches, API serialization and workspace return
  context. These tests have not run locally; CI and dev interaction checks
  are still required. The separately reported FEC candidate-source HTTP 429
  remains an upstream refresh issue, not a profile-matching dependency.

**2026-11-12 — Candidate campaign-money foundation (awaiting CI/dev validation)**
Added a bounded first `/money` view and a new FEC candidate-finance pipeline.
This is a partial Step 2 release, not completion of the campaign-money plan.
The source-qualified FEC candidate ID identifies a candidate registration or
financial summary, not a federal legislative person: it never replaces
Bioguide, creates a member, or implies a name-based identity match. The
separately refreshed Elections catalog is joined only on the exact candidate ID
and finance cycle; missing matches remain missing.

- The unkeyed FEC [all-candidates financial summary](https://www.fec.gov/campaign-finance-data/all-candidates-file-description/)
  and [candidate–committee linkage](https://www.fec.gov/campaign-finance-data/candidate-committee-linkage-file-description/)
  bulk archives are size/row bounded, shape checked and atomically staged.
  Their individual archive SHA-256 hashes, optional publisher `Last-Modified`,
  fetch time and locally computed content revision are retained. The complete
  parsed pair replaces only its own finance cycle in one transaction. File
  parsing does not independently prove the publisher's coverage is complete.
  The FEC publishes the two files independently, not as a verified simultaneous
  publisher snapshot; their modification times may differ.
  The source uses the existing FEC request budget, is tracked as
  `fec_candidate_totals`, and is scheduled for 12:00 UTC when scheduling is
  enabled. The FEC's observed archive redirect is restricted to its matching
  HTTPS GovCloud object, with a separate request-budget reservation per hop;
  an unexpected destination fails closed. Migration `0018` creates the new
  tables. Some source linkage rows report four-digit candidate election years
  outside the supported 1900–2100 range. Those publisher values are preserved
  and flagged as unverified rather than treated as election evidence.
- New candidate amounts use exact PostgreSQL decimals and JSON decimal strings;
  chart and table labels use integer cents. The existing member-finance table
  remains a separate floating-point source; no precision is recovered by
  casting it. Its reader now accepts the publisher's `last_cash_on_hand_end_period`
  and `last_debts_owed_by_committee` fields. Existing rows change on their next
  successful finance refresh.
- Candidate comparisons filter by office, two-year finance cycle and the same
  latest reported coverage-end date. They show gross receipts, not unique
  contributions. The FEC warns that transfers among authorized committees can
  double-count activity; committee and candidate totals are never added
  together. Candidate absence is not zero, reporting schedules can differ even
  with the same end date, and a Senate finance cycle is not an election year.
  Location filters use source-reported candidate state/district, not a
  boundary-vintage or donor-residence geographic join.
- Tables, exact amount labels, accessible chart data and a bounded pixel stack
  share a stated per-block dollar scale for the candidates shown. Links from the
  Elections catalog preserve the cycle and return filters. The explicit return
  link targets the originating candidate row when it is still present; browser
  scroll and focus behavior still require dev verification. A separate detail
  chart compares selected source-reported contributions, loans and transfers
  without adding potentially overlapping fields. The existing member
  donation ledger now describes its one-committee, cached source rows as
  incomplete/unreconciled rather than claiming every gift is represented.
  The existing member card labels positive-category shares as a subset and
  compares itemized/unitemized amounts only when both are reported and nonnegative.
- Donor-area analytics, amendment-safe receipt reconciliation, contributor and
  organization rankings, independent expenditures, historical parity and
  publication-use approval are still outstanding. No new donor identity
  dataset or donor export is introduced. FEC contributor information has
  [solicitation and commercial-use restrictions](https://www.fec.gov/updates/sale-or-use-contributor-information/);
  a disclaimer is not approval for expanded use on a donation-funded site.
- Candidate and calendar pagination now request unique source-ID order, while
  calendar output remains date ordered. Candidate pagination rejects mismatched
  publisher counts when the FEC explicitly marks them exact.
  Approximate counts still use the terminal boundary and duplicate-ID checks;
  OpenFEC provides no verified consistent-snapshot token. Election source dates
  use the shared date normalizer, with timed events reduced to FEC-local dates
  and exclusive all-day ends converted to inclusive dates. The calendar's
  upstream range includes the whole final day of the selected year. Migration `0019`
  marks successfully normalized event rows; older ambiguous end dates are
  withheld until refresh. The marker is per-row so even an older worker that
  replaces a snapshot cannot accidentally certify its raw end dates.
  Each election API response reads coverage and records from one database
  snapshot. FEC calendar event IDs are not permanent identifiers. Regression
  tests were added for CI. No local tests, builds or application processes were
  run.

**2026-11-12 — Election CI and bill-ingestion safety fixes (awaiting CI/dev validation)**
Election responses now include a UTC generation time, so the page uses the
shared source-freshness rules without reading the clock during React render.
Election and status pages reject missing or invalid reference timestamps rather
than labeling data fresh.
Congress.gov cosponsor rows require a valid Bioguide ID; missing or malformed
IDs withhold the bill bundle instead of silently dropping a cosponsor before
replacement. No local tests or build were run.

**2026-11-12 — Compact bill timeline (awaiting CI/dev validation)**
Removed the repeated "How this was determined" disclosure from
`frontend/components/BillProgress.tsx`. The compact milestones, dates, outcome
notes, and no-probability caveat remain; a short Congress.gov source line points
to the complete Action Timeline on the bill page. Milestone inference and its
regression cases are unchanged. Static checkout only; no local tests or build.

**2026-11-12 — Incomplete bill child bundles are withheld (awaiting CI/dev validation)**
Congress.gov child pagination now fails explicitly at its page cap, and an
invalid required child row rejects that bill's full detail bundle instead of
silently staging a shortened action/cosponsor list. Complete bundles remain
upsertable, while the run is recorded partial whenever a required bundle is
withheld; existing stored rows are not replaced with incomplete data.

**2026-11-12 — FEC candidate catalog (awaiting CI/dev validation)**
Added a bounded, complete-snapshot OpenFEC candidate catalog for the configured
two-year finance cycle, with separate publisher-reported election years, office,
state, district, candidate IDs, and status. The candidate-list schema does not
document principal committees; an empty passthrough array is not evidence that
none exist. The page groups source records by office/state/district and supports
validated filters. FEC registration is explicitly not treated as ballot access,
a win, or members-elect; state election-office sources, official results, and
the incoming Congress remain unintegrated. A full snapshot replaces only its
own cycle in one transaction; capped, malformed, unstable, or interrupted
pulls leave the last complete snapshot intact. Candidate refresh is tracked and
scheduled after campaign-finance refresh. No local tests/builds were run.

**2026-11-12 — FEC election-date calendar (awaiting CI/dev validation)**
Added a daily, cycle-year snapshot of OpenFEC's explicit “Election Dates” calendar
category, which includes primaries, general/special elections, runoffs, and party
conventions, using exact-count pagination and atomic replacement. The Elections
workspace labels these as FEC calendar events, not state ballot certification,
results, or a complete state/local calendar. Events retain their FEC event IDs
and source details; no identity match or member-elect inference is made. The
official API describes nightly updates and a 100-result page limit; this source
shares the existing FEC key and request budget. API terms and reuse rights remain
unasserted in the source registry. The API supplies no event revision token, so
the recorded revision hash is GovMap's local content hash and daily refresh is
the correction mechanism. No local tests/builds were run.

**2026-11-12 — Data pipeline status page at `/status` (awaiting CI/dev validation)**
The source-freshness panel moves off the Federal overview to its own page, so
the overview's side column is kept for branch data. No new upstream sources,
pipelines, migrations or npm packages.

- **`GET /api/sources`** (`app/routers/data_sources.py`, schema
  `app/schemas/data_sources.py`, read-only, no upstream calls): every source in
  `app/sources.py` with its title, publisher, public endpoint URLs (each marked
  official or community-maintained), whether the publisher requires an access
  key (never the key or its variable name), and its last successful refresh.
  Like `/api/overview`, it reads only `pipeline_status.last_success`; run
  outcomes, record counts and error detail stay on the authenticated
  `/internal` endpoints. `/api/overview` now shares the same `last_successes()`
  query and still returns `sources` for its chart attributions.
- **`/status` page** (`frontend/app/status/page.tsx`): Capitol banner, counts of
  current / stale / not-yet-loaded sources and of sources fetched only from
  official publishers, then one card per source with its freshness badge,
  plain-language schedule, exact last success, stale threshold and endpoints,
  plus an explanation of what "current" means and links to coverage, the
  source register and Security. The register link is pinned to the deployed
  commit (`APP_COMMIT_SHA`, from the `SOURCE_COMMIT` build arg) so it resolves
  on dev before `main` has the file; builds without a commit omit it. Reachable from the menu and search (`status`,
  `pipeline`, `freshness`; registry entry in `lib/sections.ts`), the footer,
  and a "Data status" link beside the overview's "as of" time.
- `lib/freshness.mjs` gains `describeCadence()` and `formatHours()`, derived
  from the same cadence table that drives staleness.
- Tests: `backend/tests/test_data_sources.py` (registry order, last success
  only, no internal fields or detail, no credential-bearing endpoint URL) and
  new cases in `tests/freshness.test.mjs` and `tests/sections.test.mjs`, all
  already in CI. Nothing was run in this static checkout. Still to confirm on
  dev: the page in both themes and on mobile, the overview without the panel,
  and the menu/search/footer links.

**2026-11-12 — Source and coverage register: initial Group 2 inventory**
Added [the register](docs/source-coverage-register.md) covering existing runtime
sources and lazy upstream callers, Congress.gov endpoint families, OpenFEC
families, roster files, HUD and proposed GovInfo access. It distinguishes stored
fields from discarded metadata, bounded acquisition from verified completeness,
and public documentation limits from unverified account quotas. Rights,
identity, date-precision, storage and backup gates remain explicit; no credentials,
new pipelines, quota changes or infrastructure are introduced. Next priorities:
explicit partial bill subresources, correction refresh/checkpoints and measured
coverage. The register is a baseline, not a claim that all access is exhausted.

**2026-11-12 — Bill progress stepper, white light-mode header, smaller search, no scroll blanking (awaiting CI/dev validation)**
Fixes from the visual-foundation review on dev, plus a status timeline on every
bill page. No new upstream sources, npm packages or LLM text.

- **"Where it stands"** (`components/BillProgress.tsx`, pure helper
  `lib/bill-progress.mjs`): every bill page shows a stepper for its path to law
  — introduced, committee, each chamber, the President, law — or the shorter
  path for concurrent and simple resolutions (a constitutional-amendment joint resolution
  ends at "Passed Congress", since ratification is up to the states). It shows
  a headline, what has to happen next, a progress bar and an outcome pill
  (Became law, Agreed to, Stopped, Ended, In progress) in place of the old
  status pill. Each state is read from the bill's Congress.gov action log; the
  short source note points to the full Action Timeline below the stepper. The
  helper handles veto, pocket veto, veto override (passed or
  failed), a measure failing in its first chamber, House/Senate differences,
  and rule resolutions that only *mention* the bill (those aren't counted as
  its passage). A bill from an earlier Congress that never finished reads
  "Ended". For that, `GET /api/bills/{id}` now includes `current_congress`
  (`settings.congress_number`, which must move to 120 in January 2027).
  Unresolved differences have their own incomplete milestone, including for
  concurrent resolutions. An official signature establishes enactment even if
  the law number has not arrived. The visible caption distinguishes milestones
  from odds, and failed votes are not described as irreversible.
- **Header:** white with the light logo in Light mode, the dark panel color
  with the transparent logo in Dark mode (the two logos swap in CSS with a fixed
  box, so there is no flash or height change). It is no longer translucent
  navy, so About and every other page get the same bar. The menu blade stays
  navy.
- **Search:** the centered column is 32rem (was 36rem) with less vertical
  padding, closer to a normal search-engine bar. `UniversalSearch` and
  `HomeZipChip` take a `tone` — `bar` (theme-aware, for the header) or `chrome`
  (navy, for the menu blade) — so the dropdown follows the page theme.
- **No more blank space while scrolling:** `Reveal` used to hold content
  invisible until JavaScript loaded and an IntersectionObserver saw it, so
  long lists (about 540 member cards) showed blank space on fast scrolls. It is
  now a CSS lift with no opacity gate, so content is visible from server render,
  including immediate deep scrolls and restored positions. Stagger is capped at 300 ms
  everywhere (the members list was uncapped at 20 ms per card). Reduced-motion
  users get everything immediately. Portraits keep a tinted circle while they
  download.
- Tests: `tests/bill-progress.test.mjs` (abridged real logs and synthetic regression cases:
  enacted, vetoed with failed and passed overrides, pocket veto, failed in the
  first chamber, resolutions, a constitutional amendment, differences, ended,
  no history, status-only law, signature-only enactment, concurrence, unresolved
  resolutions, reconsidered passage and ordinals) joins the CI node test list. Nothing
  was run in this static checkout. Still to confirm on dev: the header in both
  themes, the logo swap, search size and dropdown, the blade search, scrolling
  the members list, and the stepper on an enacted law, a vetoed bill, a
  resolution, a bill in committee and a 118th-Congress bill.

**2026-11-12 — Visual foundation: Light/Dark themes, dashboard kit, federal overview at `/` (CI passed; deployed to dev)**
First design-system slice of the dashboard plan (Group 1). `/` becomes a
three-branch Federal overview built only from data GovMap already loads; the
map moves to its own route. No new upstream sources, npm packages or LLM text.

- Map **Reset** keeps its animated zoom-out to the default view.
- **Themes:** System (default), Light or Dark from a header sun/moon toggle or
  the menu. Every themeable color is an `r g b` CSS variable
  (`tailwind.config.ts`), so existing classes follow the theme and semantic
  tokens (`canvas`, `panel`, `sunken`, `line`, `ink`, `series-*`) serve new
  surfaces. An inline script from `lib/theme.mjs` sets `data-theme` before first
  paint, so there is no flash and the CSP is unchanged. The choice is kept in
  localStorage (now listed on the Privacy page) and syncs across tabs. Surfaces
  marked `.chrome` (header, menu, banners, footer, map status bar) stay
  navy-and-white in both themes.
- **`GET /api/overview`** (`app/routers/overview.py`, read-only, no upstream
  calls): chamber balance (shared `chamber_balance` with `/api/summary`), roll
  calls per chamber per week, current-Congress measures introduced per week,
  measures on file, laws enacted, the next six committee meetings (a meeting
  stored under a committee and its subcommittee is listed once), and each
  registered source's title, publisher and last success. Run status and error
  detail stay on the authenticated `/internal` endpoints. `weeks` is 4–52
  (default 12); anything else is a 422. A week that ended before a chamber's
  first stored roll call is `null` ("not collected"), never zero.
- **Dashboard kit** (`frontend/components/dashboard/`): `Panel`, `Metric`,
  `PanelLink`; `DataState` for none recorded / not collected / partial / stale /
  source unavailable / not yet integrated, plus `FreshnessBadge` and
  `LoadingBlock`; `ChartFigure`, which gives every chart a period, a one-line
  reading, legend, source, coverage and its numbers as a table; `WeeklyBars`
  (CSS bars, dashed stub for uncollected weeks); and `Hemicycle`. Pure helpers
  `lib/chart-scales.mjs`, `lib/freshness.mjs` (refresh cadences mirror
  `app/scheduler.py`; update both together) and `lib/hemicycle.mjs` (the seat
  geometry the map's status bar and cartogram already used). The plan's d3
  packages are deferred until a chart needs more than CSS/SVG.
- **Overview page** (`app/page.tsx`): a Capitol-banner header with the motto, a
  Federal/State/Local switcher (State and Local are Planned) and jump links to
  the three branches. Congress: members in office, laws enacted, measures on
  file and recent roll calls (each links to its list), House and Senate party
  balance, weekly roll-call and measures-introduced charts, and upcoming
  committee meetings. Executive and Judicial are explicit "Not yet integrated"
  panels naming the official sources planned for them. A pipeline panel shows
  each source's publisher and whether it is current against its schedule.
  **Coverage caveat:** measures and laws count the bills GovMap holds (those
  sponsored by current members plus recently updated ones), so the page says
  "on file" and never presents them as official totals.
- **Routing:** the map is now `/map` (`/congress` redirects there; Back links on
  member and committee pages return to it, and the saved map view belongs to
  `/map` history entries). The section registry adds "Federal overview" at `/`,
  an empty search offers six shortcuts, and choosing a ZIP on the overview opens
  the map and flies to the area.
- Tests: backend `test_overview.py` (week boundaries; balance, activity,
  meeting de-duplication and freshness; uncollected weeks) and `weeks` 422s in
  `test_asgi_stack.py`. Frontend `theme`, `hemicycle`, `chart-scales` and
  `freshness` node tests join CI, and `sections.test.mjs` covers the new routes.
  Nothing was run in this static checkout. Still to confirm on dev: no theme
  flash in any mode, toggle/menu/tab sync, dark-mode contrast, Reset animation,
  map restore on Back, ZIP from the overview, and the overview at phone, tablet
  and desktop widths.

**2026-11-12 — Persistent header, centered command search, enacted-laws view (CI passed; deployed to dev)**
Second navigation slice: make every live part of the app reachable from one
centered search box, and give "what recently became law" a truthful view.
Nothing planned is presented as available.

- One section registry (`frontend/lib/sections.ts`) drives both the menu and the
  search box's section shortcuts, so a destination can't be live in one and
  missing in the other. Live: map, members, bills, recently enacted laws, votes,
  and the About/Security/Privacy/Support pages. Elections, Campaign money,
  Accountability, Executive and Judicial are badged **Planned** and link to the
  About coverage list. Shortcut ranking always puts live destinations first.
- `SiteHeader` is mounted once by the root layout instead of by 13 pages and
  components, so it persists across navigation (the error screen now has it
  too). On desktop it is a three-column grid with equal side tracks, keeping the
  search on the viewport's true center whatever the logo, ZIP chip or menu
  button widths. The menu lists live sections, an "In development" group and the
  project pages, and highlights the most specific active section
  (`/bills?status=became-law` highlights the laws view, not Bills).
- `UniversalSearch` is now an ARIA combobox command bar. A 5-digit ZIP sets your
  area; otherwise section shortcuts come before member/bill/vote/committee
  results. ↑/↓ move through every suggestion, Enter (or the mobile Go key, via
  form submit) opens the highlighted one, Escape closes the suggestions without
  also closing the menu, and `/` or Ctrl/⌘+K focuses the desktop bar. Record
  search is debounced and aborted when superseded; while a newer query loads,
  the previous results stay visible but inert, so Enter can't open a result for
  a query you've already changed. Real failures say search is unavailable
  instead of "no results".
- `GET /api/bills` accepts `status=became_law` (any other value is a 422): bills
  whose Congress.gov record lists an enacted law, newest latest action first,
  undated last. `/bills` gains "Recently active" / "Became law" tabs
  (`/bills?status=became-law`); the laws view shows latest-action dates and a
  coverage note. **Coverage caveat:** `status` is only set when a bill is loaded
  in full (`to_bill_row`, from `bill.laws`); sponsored-legislation index stubs
  carry no status until enriched, so this is not yet every enacted law. No schema
  change: `status` is unindexed, and a scan of the ~19k-row table is cheap.
- About's coverage section is the `#coverage` anchor target and adds a "Deeper
  into Congress" group (Elections, Campaign money, Accountability; all Planned).
- Tests: `frontend/tests/sections.test.mjs` (registry consistency, ranking,
  live-before-planned) joins frontend CI. It imports `lib/sections.ts` directly
  through Node 24 type stripping, which is why that file stays import-free,
  erasable-only TypeScript. Backend: `test_asgi_stack.py` 422 cases plus the
  filter's SQL, and Postgres-backed `test_bill_list_filters.py` for filtering,
  ordering and paging. Nothing was run in this static checkout. Still to confirm
  on dev: search centered within a pixel with and without the ZIP chip,
  keyboard/shortcut behavior, the mobile menu search, and the laws tab.

**2026-11-12 — Workspace navigation first slice (deployed to dev; map → member → Back confirmed)**
Start the approved dashboard overhaul with the map-return defect, not visual
decoration or new data sources. This is a staged foundation, not completion of
the wider three-branch/dashboard plan.

- Map chamber, viewport and selected seat now live in a root-level provider.
  Versioned localStorage saves the last view across restarts; per-history-entry
  snapshots preserve distinct Back/Forward positions. Invalid/incompatible
  snapshots and unavailable storage produce visible notices. Reset restores the
  national House view without clearing the separately stored home ZIP.
- Restoring a map suppresses the initial home-ZIP fly-to; deliberately choosing a
  ZIP still moves the map. JavaScript fly-to animation respects reduced motion.
- Member profile, contributions and expanded presentation have separate
  query-addressed history steps. Expansion stays in the panel instead of leaving
  the map; Back takes one step and Close exits the owned panel journey. Direct
  links do not blindly call browser Back. Native Next history metadata is retained.
- A native dialog provides focus containment and background inertness. Header and
  detail share a reference-counted body-scroll lock; closed menu controls are inert.
  Member-detail requests are aborted when superseded/unmounted.
- Profile/contribution scroll positions are attached to history entries. The
  contributions ledger stays mounted while switching views within the same
  member panel, retaining its filters. Standalone member routes remain available.
- Added pure state/URL/history regression cases to frontend CI; no tests/builds
  were run in this static checkout. CI/type-check and deployed browser validation
  are still required, especially map -> member -> contributions -> expand ->
  Back/Forward/Close, refresh/restart, blocked storage and mobile/reduced motion.
- Follow-on slices still include the persistent route-group shell, contextual
  bill/vote/committee panels, broader filter/scroll restoration, centered section
  search, themes, dashboard data and the Executive/Judicial integrations.

**2026-11-12 — UX pass 1: app at the root, About/Support/Security pages**
First UX increment after the foundation closeout. Frontend only; no schema,
API or data change.

- `govmap.us` now opens the map directly: the `/congress` page moved to
  `app/page.tsx` and `/congress` is a permanent redirect to `/` (query string
  carried through, so `?member=` deep links still work). The marketing landing
  page, `ThemedSection` and `GovmapWord` were removed; `SiteHeader` lost its
  unreachable marketing variant and the `variant` prop.
- The footer's Capitol-photo/navy-scrim look is now a shared component
  (`components/PageBanner.tsx`: `CapitolBackdrop`, `PageBanner`, `BannerCard`)
  used by the footer, `/about`, `/support`, `/privacy` and `/security`. Other
  app pages adopt it in later passes.
- New `/about` (mission, ambition, coverage clearly badged Live vs Planned —
  only Congress is live — principles, the sources actually in use) and
  `/support` (Ko-fi, Buy Me a Coffee, Liberapay). Patreon, Open Collective,
  thanks.dev and the fiscal-sponsor note were removed.
- `/security` rewritten as "Security & Transparency": open source (GPLv3, CI
  gates, pinned dependencies), transparency (sourced records, no AI content,
  donation-funded), public data only, plain-English protections, and the
  disclosure policy. Its scope no longer lists the nonexistent
  `api.govmap.us`.
- The official `@govmapus` Mastodon/Bluesky/Instagram accounts and
  `support@govmap.us` are confirmed by the operator and linked
  (`siteConfig.contactEmail` is set).
- The side menu ends with About and Support links; "Congress" is now "Map".
- Bill pages label the summary "(official CRS summary)"; the empty state
  explains CRS hasn't published one, instead of implying a plain-English
  rewrite.
- Follow-up candidate: `services/bill_enrich.enrich_bill` returns early once
  `enriched_at` is set, so a bill first enriched on view before CRS published
  its summary may never pick it up (the scheduled `congress_gov_bills` pull
  does refresh the bills it covers). Address in the data-groundwork phase.

**2026-11-11 — Final foundation closeout (closed 2026-11-12: Go with named follow-ups)**
The operator approved a finite backup/security/reliability closeout before
incremental UX, data and features. It started from baseline `c76974b`
(dev/main aligned, CI green) and ships as `03929f9` (PR #34), which passed CI
on `main` and `dev`. Production's public `/health` reports `03929f9` for the
frontend and backend; the backend applies migrations before it serves, so
production is at schema `0016`. The operator reports dev redeployed at the
same release.

- Keep the working `backups` and `pgbackrest` sources and the existing
  external backup product. Independent destination drills are explicitly
  deferred and are not a release gate; prior job-selected recovery evidence
  remains valid within its stated limits.
- The logical bundle now includes allowlisted non-secret deployment
  templates, backup settings, source provenance and the recovery guide under
  its existing checksums. Runtime secrets and other deployment overrides
  remain in the operator's vault. New image/config tests passed CI.
- The static code review found cached bill text was returned forever, even
  after a bill-detail refresh. The operator approved fixing it in this
  closeout. Migration `0016` adds a nullable cache revision; existing text is
  retained and revalidated lazily. Detail refreshes invalidate the cached
  revision, and a short post-fetch row lock prevents an old in-flight request
  from replacing newer text. The response shape and readable-version fallback
  are unchanged; concurrent revision changes use the existing 503 UI state.
  Regression tests cover legacy/stub caches, both detail writers, identity-map
  refresh, failed upstream calls and concurrent cache writers. They passed CI
  at `72a52d7`; migration `0016` is deployed in dev.
- Read-only operator checks show schema `0015`, database sizes of 161 MB
  (dev) and 191 MB (production), low observed connection use and about 106 GB
  available on the shared filesystem. This is evidence against an immediate
  database replacement, not a prediction of unlimited future capacity.
- Dev archiving is on with successful archives and no recorded failures.
  Production's stanza was initialized while its archiving was off. After the
  `03929f9` release the operator enabled production archiving, and its
  archive-check and full-backup heartbeats both turned green; each is sent
  only after a successful run. Production's daily logical bundle exists: a
  root terminal lacking directory access
  initially gave a misleading missing-file result; uid 70 verified it.
- The operator confirmed immediate failure-alert email delivery. No additional
  missed-interval drill is required for closeout. Application-row rollback,
  the reboot and unattended operation passed (below).
- A risk-based baseline security review found no high-confidence exploitable
  issue in inspected paths. This is not a blanket security certification.
  A follow-up static security review of the new backup executable/configuration
  changes and revision-aware text cache also found no exploitable issue.
  A further review of the operator runbook's commands found no data-loss,
  wrong-environment, secret-exposure or isolation hazard; its one lower-risk
  note (name-filtered container selection) was fixed in `9c986c0`. CI passed
  at `72a52d7` and `9c986c0`.
- The general static reliability review found one more input-validation gap:
  the public bill, vote and member lists accepted a negative `limit`/`offset`
  or an out-of-range integer filter, which PostgreSQL rejects at execution
  time (a 500 instead of a 422). They now share bounded paging (`offset`
  ≤ 1,000,000, `limit` ≥ 1, int-safe `congress`/`session`), as does the
  donations ledger's offset. ASGI regressions passed CI. A worker-shutdown
  cancellation releases a source lock before its pull thread exits; staging
  publication is atomic, so this narrow window is an accepted follow-up,
  not a blocker. Frontend data pages handle API failures and have error
  boundaries.
- The recovery guide now includes environment-identity guards, newly labeled
  isolated Docker targets, logical/PITR procedures, guarded A/B row cleanup,
  whole-host recovery responsibilities and a finite reboot/automation check.
  New CI checks parse its Bash and embedded Python without executing server
  operations. Pasted blocks now use fill-in values instead of interactive
  prompts, which consumed the next pasted line.
- **Application-row recovery drill passed in dev (2026-11-12 UTC).** With the
  scheduler off and the web services stopped, bill `hr9381-119` was set to
  marker A (committed 01:51:04.746 UTC), a database-clock target
  `2026-11-12 01:51:04.748183+00:00` was recorded, and marker B was committed
  at 01:51:06.752. A fresh job-selected Duplicati restore of the complete
  `pgbackrest` source (WAL through `…076`; destination unidentified) was
  restored from the pre-test full backup `20261111-172302F` into a new
  labeled, network-less volume. Recovery stopped before B's commit
  (transaction 1101), promoted to timeline 2 with archiving off, and the
  restored bill held exactly A at schema `0016` (539 members, 19,489 bills,
  283 votes). Guarded cleanup restored the live title and `updated_at`
  (`AWARE Act`, `2026-11-09 12:24:09.606144+00`) with zero markers left; the
  target, volume, scratch repository and private drill files were removed.
  Duplicati 2.3 restored the folder's contents directly into the chosen
  directory; the runbook now finds the repository root instead of assuming a
  `pgbackrest` subfolder.
- **Reboot and unattended operation passed (2026-11-12 UTC).** The operator
  rebooted the shared host at about 02:33 UTC. Duplicati was enabled, started
  by itself with its restart-delay drop-in, and later completed a job
  unattended. Dev's three heartbeat checks are green: the 02:30 logical
  backup, the 03:30 full backup after the reboot, and the 15-minute archive
  check. The read-only log and manifest check was not rerun; these
  success-only heartbeats are the recorded evidence. Each environment now
  has its own three checks (`govmap-dev-*`, `govmap-prod-*`), as documented
  in the runbook.
- **Duplicati UI exposure found during the reboot check.** The host service
  ran with its UI password on the command line, where local users can read
  it through `ps` or `systemctl status`, and its UI listened on all
  interfaces with host-name checking disabled. The service runs as root, so
  UI access is root-equivalent. The operator rotated the password. The
  runbook now requires a loopback-only UI reached through an SSH tunnel and a
  password set once from a root-only file; verifying that end state is
  follow-up 1.
- Since the security-reviewed `9c986c0`, only documentation changed
  (`fe6b856`, `71c6364`).

**Readiness decision: Go with named follow-ups.** Incremental UX, data and
feature work can start on this foundation. This is not a claim that the
system is invulnerable or that the database supports unlimited growth.

| Area | Result |
| --- | --- |
| Recovery artifacts | Daily logical bundle with a checksummed non-secret config snapshot, plus the pgBackRest repository; secrets stay in the vault |
| Database recovery | Logical, LSN, clock-time and application-row restores passed in isolated targets; dev was left clean |
| Automation | Real success-only heartbeats in dev; production archive and full-backup heartbeats green |
| Reboot | Operator-controlled reboot; Duplicati auto-started and ran a job unattended |
| Code and security | No high-confidence exploitable issue in reviewed paths (not a certification); confirmed bugs fixed; CI green at `03929f9` |
| Database suitability | PostgreSQL 16 at about 160-190 MB with about 106 GB free and low connection use; adequate for incremental work, planned per slice |
| Operator usability | One runbook for setup, monitoring, restore drills and cleanup |
| Scope boundary | Per-destination Duplicati restores deferred by the operator and not claimed |

Follow-ups (none blocks feature work):

1. Confirm the Duplicati UI listens only on loopback, `--webservice-password`
   is gone from `DAEMON_OPTS`, and `/etc/default/duplicati` is `root:root 600`.
   Do this first; a leftover option restores the old password at each start.
2. Add production's `pgbackrest` folder to its Duplicati job and confirm the
   next unattended run. Until then, production's point-in-time recovery
   exists only on this host.
3. Confirm `govmap-prod-logical-backup` turns green after its first 02:30 UTC
   run; a never-pinged check cannot alert.
4. Confirm the dev worker's `SCHEDULER_ENABLED` was restored after the row
   drill.
5. Previously accepted: the worker-shutdown lock-release window, deferred
   per-destination restores and optional Duplicati settings encryption.

Reopen backup engineering only for an infrastructure or persistence change,
an actual failure or a demonstrated capacity problem.

**2026-11-11 — Local pgBackRest PITR with Duplicati off-site**
Implemented on `dev`; CI is green and services are healthy in dev. In dev,
the stanza is created, WAL archiving and the archive check succeed, the first
full backup completed and `pgbackrest info` reports `ok`. One Duplicati job
completed without warnings. Isolated restores of job-selected snapshots
replayed WAL to a post-backup LSN and to a clock-time target between two
WAL-only marker commits. PostgreSQL 16.15 promoted at revision `0015`;
representative row counts matched dev. The source destinations were not
identified. Separate destination drills were subsequently deferred by the
operator; application-row rollback remains in the closeout. Dev's
logical-backup service is enabled and its
catch-up run published a bundle. A job-selected copy passed checksums and
restored into an isolated PostgreSQL instance at revision `0015`, with the
same representative counts. Its source destination was not identified.
Production is unchanged. No database schema migration. No backup product
beyond Duplicati was added.

- A custom PostgreSQL 16 image installs pgBackRest. Archiving remains off
  unless `GOVMAP_PGBACKREST_ENABLED=true`, and the repository directory is
  prepared as private uid/gid `70:70`. Create the stanza while archiving is
  still off before enabling it.
- The pgBackRest sidecar shares the repository and socket plus read-only
  PostgreSQL data files. It checks archiving every 15 minutes, retries failed
  full backups every 15 minutes, creates daily full backups, and uses
  seven-day time-based full-backup retention. WAL archiving is asynchronous
  with a 5-minute timeout and a 4 GiB queue cap that protects the database
  disk by dropping excess WAL; a cap event creates a PITR gap.
- The independent logical `pg_dump` bundle returns to once daily. One
  Duplicati job copies both `backups` and `pgbackrest`; Duplicati 2.3+ backs
  up to its first destination and copies the files to each additional
  destination after a successful run. Bootstrap, heartbeat, sizing, restore
  and operator deployment steps are in
  [docs/backup-service.md](docs/backup-service.md).
- Off-site PITR is bounded by the most recent complete Duplicati copy of the
  repository, not by the local WAL archive. CI builds and scans the custom
  database image and tests scheduler/config/Compose behavior. The operator
  has deferred independent destination drills for the current deployment.
  The clock-time drill did not modify application
  rows, so it did not demonstrate rolling back an application-data change.
- Dev's Duplicati job is configured for a 30-minute schedule. Its host
  systemd service is enabled and active, with a 15-second restart delay. One
  automatic job run completed without warnings or errors; service recovery
  after reboot and the next scheduled pgBackRest full backup remain to be
  observed.
- Dev uses separate heartbeat checks for archive checks, pgBackRest full
  backups and logical bundles. The archive and logical checks received
  successful job pings; the full-backup check awaits its first scheduled run.
- The first CI run failed two checks, both repaired. The backup Compose test
  sliced the backup service to the end of the file and picked up the new
  `pgbackrest` service; service blocks now end at the next service or
  top-level key. The image scan first covered the PostgreSQL base once it
  became a built image and found fixed zlib, libxslt and krb5-libs CVEs in
  the pinned digest. The database Dockerfile now carries a floor for each
  (remove them once a base digest bump ships the fixes), and Dependabot
  watches `/database`.
- Alpine's `pgbackrest` package depends on the generic `postgresql`
  provider, which apk satisfied with a PostgreSQL 18 server beside the
  official 16 build. An empty virtual `postgresql` package now satisfies it,
  a unit test checks that it is declared first, and CI asserts the image
  holds exactly one `postgres` server.
- The database image gets Alpine 3.24's pgBackRest (currently 2.58) and the
  sidecar gets Alpine 3.22's (currently 2.55). They exchange only repository
  files and never use pgBackRest's remote protocol, where matching versions
  are required, and the 2.56 to 2.58 release notes list no repository-format
  change. Dev has completed stanza creation, a check, a full backup and
  isolated LSN- and clock-time-targeted restores. Per-destination recovery is
  explicitly deferred. Check compatibility when updating either image;
  matching version numbers alone is not a new closeout requirement.
- The first dev `info` call exposed two incompatibilities: the 2.55 sidecar
  rejects `archive-push-batch-size`, and pgBackRest interprets application
  variables named `PGBACKREST_*` as its own options. The unsupported setting
  was removed from the shared config, application controls now use
  `GOVMAP_PGBACKREST_*`, and the operator must remove the old names from
  Coolify. Before the first backup, `info` reporting no valid backups and no
  WAL is expected; invalid-option warnings are not.
- The first Coolify deploy failed because Compose bind-mounted
  `backup/pgbackrest.conf`. Coolify resolves relative bind sources on the
  host, where repository files don't exist, so Docker created an empty
  directory there and PostgreSQL could not start. Both images now bake the
  config in (`database/pgbackrest.conf` must match `backup/pgbackrest.conf`),
  and a unit test rejects any repository file bind mount in the PaaS Compose
  file. On a host that hit the failure, the leftover empty
  `backup/pgbackrest.conf` directory under the application directory is
  unused and can be removed with `rmdir`.
- The next dev deploy started everything except the worker, which crashed
  parsing an empty `API_DOCS_ENABLED`. Coolify adds its whole `.env` to every
  Compose service through `env_file`, so the worker received an API-only
  variable its own `environment` block never sets, while the backend's
  `${API_DOCS_ENABLED:-false}` turned the same empty value into `false`.
  Settings now treat empty environment values as unset (`env_ignore_empty`);
  non-empty invalid values still fail startup. The same injection means every
  container, including the frontend and cloudflared, receives every Coolify
  variable and secret; Compose cannot opt out, so keep only deployment values
  in Coolify and treat all GovMap containers as one trust boundary.
- Before acceptance, a source check found the scheduler read full-backup
  times from `.[].db[].backup[]`, but pgBackRest's `info` JSON puts `backup`
  beside `db` on each stanza. The scheduler would have seen no full backup
  and taken an extra one on every container restart. It now reads
  `.[].backup[]`, and a test runs the script's own filter through real `jq`
  against JSON in pgBackRest's shape; the scheduler-flow tests' fake `jq` had
  masked the error.

**2026-11-11 — R2 shared rolling-hour request budgets (migration 0015)**
Implemented on `dev`; CI and dev deployment acceptance are pending. No local
tests, builds or application runs. No new dependency or database service.

- `upstream_budgets` stores one lock/initialization row per source.
  `upstream_requests` stores committed reservations, not credentials or URLs.
  Admissions lock the source row, use the database clock, prune expired
  attempts, enforce both scope and source totals, and commit before HTTP.
  Failed requests, retries, cancellation and restarts never refund usage.
- API and worker shares remain 1000/3500 (Congress), 250/650 (FEC) and 500/100
  (GovInfo). Manual worker processes share the worker allocation. `TOTAL_*`
  caps all scopes at 4500/900/600 by default. Per-process concurrency guards
  remain, including the public thread's cancellation protection.
- All three existing budgeted clients use the same admission path. JSON
  redirects are disabled; validated bill-text redirects each reserve again.
  Admission has a five-second timeout and no fail-open fallback. Database
  errors log only their type. Public 503 responses distinguish exhaustion,
  the initial hold and an unavailable ledger, without exposing exception text.
- Approved transition: a one-time 60-minute upstream hold begins with the
  migration, because old in-memory usage cannot be reconstructed. Stop old
  API/worker containers before migrating, never run mixed versions. Ordinary
  redeploys do not reset this hold. Cached/database-backed pages stay up;
  fresh upstream requests report the hold with 503/Retry-After.
- CI regressions cover eight independent processes, scope/total ceilings,
  expiry and reduced limits, restart/failure/cancellation persistence, the
  initial hold, missing state/schema, lock timeouts, redirects and no HTTP
  on denied admission. The existing migration job checks up/down and drift.
- Scope is one environment's database, not a cross-database or cross-server
  quota service. Dev and production must retain separate source credentials.
  Restore procedures must drain old usage for one hour before reusing a key.

**2026-11-11 — R2 worker split: scheduled refreshes leave the API process**
Roadmap R2's first item and the ownership half of immediate work queue item 5.
No schema migration. CI is the only test run; nothing was executed on the
static checkout.

- *Worker service:* `python -m app.worker` runs the eight refresh jobs in a new
  `worker` service in `docker-compose.PaaS.yml`, built from the backend image.
  The backend's `SCHEDULER_ENABLED` is fixed to `false` in that file, so
  exactly one process schedules; the variable now controls the worker. The
  legacy `docker-compose.yml` is unchanged and still schedules in-process.
- *Schema gate:* the worker never migrates. With scheduling enabled it polls
  `alembic_version` (5 s per check) for up to 5 minutes until it equals its
  image's head, then starts the scheduler; otherwise it exits non-zero and the
  restart policy retries. A database at another revision (say, after a
  rollback) never matches, so no refresh writes to a schema its code wasn't
  built for. While the database is unreachable it logs only the exception
  type, never driver messages that can carry credentials. With scheduling off
  it never connects.
- *Health and shutdown:* a heartbeat file touched every 30 s backs the
  container health check, which fails once it is 120 s old. SIGTERM stops
  scheduling and gives refreshes in flight 15 s, inside a 30 s grace period,
  to record their outcome and release their advisory locks. Each is cancelled
  once: a second cancellation would interrupt that cleanup. A refresh
  cancelled before recording a result is stored as `abandoned` rather than
  `error`, and doesn't alert; one that already recorded `partial` stays
  `partial`.
- *Request budgets:* budgets are counted per process, so the PaaS compose
  splits each hourly budget between `API_*` and `WORKER_*` variables:
  Congress 1000/3500, FEC 250/650, GovInfo 500/100, each pair within the old
  single-process default. A test fails if a pair's defaults exceed it. The
  unprefixed variables are no longer read there.
- *Least privilege:* the worker gets the database, source-key, alert and
  refresh settings, not CORS, API docs, trusted proxies, internal-operations
  credentials or the Turnstile secret. A test pins its environment to the
  backend's minus exactly that set.
- *Logs:* the worker writes `worker.log` in the shared log volume, and each
  process rotates only its own file. `logsctl clear-logs` clears both, and
  backups include it.
- *Staging survives redeploys:* the worker's `/app/data/staging` is the named
  `worker-staging` volume. `member_sponsored` (08:00 UTC) and `fec_finance`
  (09:00 UTC) read the legislators staging the 07:00 members job writes, so a
  redeploy between them no longer makes both fail. Staging writes were already
  atomic (temp file, fsync, rename), so a stopped worker leaves the previous
  snapshot or the new one, never a partial file. Only the worker mounts it, and
  it is not backed up: each refresh rewrites it.

Released in #23 as `bf735b4`. Exact-SHA CI passed on main (run 151) and dev (run 152).
Production health independently reported matching frontend/backend SHAs.
The operator confirmed both deployments, production scheduling, idle dev,
disabled API schedulers, seeded staging and a completed scheduled source run.

**Operator note:** after deploying, remove any unprefixed
`CONGRESS_REQUESTS_PER_HOUR`, `FEC_REQUESTS_PER_HOUR` or
`GOVINFO_REQUESTS_PER_HOUR` from both resources' settings. Keep
`SCHEDULER_ENABLED=false` on test, where it now idles the worker. Run manual
refreshes with `docker compose exec worker python -m app.pipelines.refresh …`.
The new staging volume starts empty. On production, run
`… refresh members` in the worker after the first deploy so the next
sponsored-bill and finance runs have their input.

**2026-11-11 — R1 runtime and visibility: Python 3.13, run-history endpoint**
Roadmap R1 follow-up. No schema migration. CI is the only test run; nothing
was executed on the static checkout.

Released to `main` in #19 (merge `1ef900d`) after CI passed, ahead of the
worker-container change.

- *Python 3.11 → 3.13:* the backend image moves to `python:3.13-slim`
  (3.13.18, Debian 13), pinned by digest, and every CI job runs 3.13. This
  clears 6 of the 9 CPython findings Grype reported below the gate on 3.11;
  each had a fix only in 3.12+. The hash lock needed no new packages: every
  compiled dependency already had a 3.13 wheel (watchfiles through its abi3
  wheel) whose hash was in the lock. Ruff now targets py313, so the two
  generic helpers use PEP 695 type parameters. The zlib floor stays because
  the 3.13 base is the same Debian release.
- *`GET /internal/source-runs`:* returns run history, newest first, behind
  the same Basic auth as `/internal/pipeline-status` and kept out of the
  schema. Filters are validated by a Pydantic model that rejects unknown
  parameters. `source` must be a registered source and `outcome` a known
  outcome. `limit` is 1–500 and `before_id` pages back within the positive
  signed-64-bit ID range. Credentials are
  checked before filters, so a caller without them can't probe source names.
- *AGENTS.md* now describes the real pipeline contract: `record_run()`
  writes the `pipeline_status` table and the `source_runs` history, not a
  `pipeline_status.json` file.

**2026-11-11 — R1 Phase B: source registry, run history, member terms, departed members (schema 0014)**
Starts roadmap R1 (immediate work queue item 3). CI is the only test run;
nothing was executed on the static checkout.

- *Source registry:* `backend/app/sources.py` lists each of the 8 refreshed
  sources with its publisher, endpoints (official or community-maintained),
  auth variable and staging files. `rights` stays empty until a source's terms
  of use are reviewed; no license is assumed. `tests/test_sources.py` fails if
  a refresher, a registry entry and a scheduler job don't line up one-to-one.
- *Run history (`source_runs`):* every refresh attempt, whether scheduled
  (`trigger=schedule`) or run by hand (`manual`), gets a row with its code
  version, start/finish, outcome (`running`, `ok`, `partial`, `error`,
  `skipped`, `abandoned`), record and item counts, and a SHA-256 manifest of
  the staging files it loaded. Error text is stripped of configured secrets,
  `key=`/`token=` parameters, bearer tokens and URL credentials before it is
  stored or alerted. Rows older than 400 days are pruned per source.
  `pipeline_status` still holds each source's latest state for
  `/internal/pipeline-status`.
- *Overlap protection:* a run holds a per-source Postgres advisory lock on its
  own unpooled connection, so a `docker exec` refresh and the scheduler can no
  longer load the same source at once. The loser records `skipped` and is not
  retried. A row left `running` by a dead process becomes `abandoned` on the
  next run.
- *Departed members (bug fix):* the roster load only ever upserted, so members
  who left Congress stayed "in office" on the map, ZIP lookup, search and
  member list. The load now marks anyone missing from the current roster
  `in_office = false`, in the same transaction, under a guard: no departure
  is applied if any legislator record failed validation, and more than 3 at
  once is withheld (`partial`, alert, not retried) until an operator confirms
  it. Former members keep their profile pages, now labelled as former, and
  are ranked below current members in search.
- *Member terms (`member_terms`):* every term of each current member, keyed
  on (member, chamber, start date), linked to the run that loaded it. Terms
  are kept when a member departs.

**Operator note:** the first members refresh after this deploy will likely be
withheld, because members who left before now are all detected at once.
Review the bioguide ids in the alert or the run's `detail`, then confirm with
`python -m app.pipelines.refresh members --allow-roster-turnover` in the
backend container. Expect the same at each new Congress.

**2026-11-11 — R0 Phase A: supply chain, request/parser bounds, migration safety (CI green: [main run 42998076890](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42998076890))**
Completes the R0 items the first pass deferred (roadmap R0 items 4 and 6).
No schema migration; the model changes only declare indexes migrations already
create.

- *Pinned supply chain:* every base image (backend, frontend, backup, Postgres
  in compose and CI, and `cloudflared`, previously `:latest`) is pinned by
  digest, and every GitHub Action by commit SHA. Hand-edited top-level pins
  move to `backend/requirements.in`, and `backend/requirements.txt` becomes
  the install set. The `backend-audit` job compiles it with hashes on
  Linux/Python 3.11 and uploads it as the `backend-lock-<sha>` artifact;
  `test_dependency_pins.py` fails if the two files disagree on a pin.
  Dependabot opens weekly grouped bump PRs against `dev` for pip, npm, Docker,
  compose and Actions. Runtime majors (Python 3.11, Node 24, Postgres 16) are
  excluded from those PRs; changing them is a deliberate platform decision.
- *Known-vulnerability gates:* `pip-audit --strict` checks runtime and dev
  requirements. A pinned Grype image scans the four built images and fails
  on any fixable high or critical finding; the fix is a bump, never a
  suppression. The runtime images no longer ship pip/setuptools (backend) or
  npm/npx/corepack/yarn (frontend), and CI asserts that. Bumped fastapi
  0.141.1, starlette 1.10.0 (multipart, Host-header and HTTPEndpoint
  advisories), urllib3 2.8.0 (streaming decompression and chunk-line
  advisories), python-dotenv 1.2.2 and pytest 9.0.3. The first scan found
  zlib CVEs in the pinned Debian and Alpine bases that their digests had not
  yet picked up. The backend and backup Dockerfiles now upgrade zlib and fail
  the build below the fixed version. That is a floor, not an exact pin,
  because distro mirrors keep only the newest revision. Remove each floor once
  a Dependabot digest bump ships the fix.
- *Request bounds:* a pure ASGI middleware refuses request bodies over 64 KiB
  with a 413, both when declared by Content-Length and while a chunked body
  streams. Pydantic's `max_length` checks only run after the whole body is
  buffered.
- *Upstream response bounds:* every upstream fetch streams through
  `services/bounded_http.py`, under a byte cap and a wall-clock body deadline
  that starts once headers arrive. A `requests` timeout covers only each
  socket read, so a source that drips bytes could otherwise hold a worker for
  hours. A missed deadline is a `requests.Timeout`, so Congress.gov counts it
  as an outage.

  | Source | Cap | Deadline |
  | --- | --- | --- |
  | Congress.gov and OpenFEC JSON | 8 MiB | 60 s (30 s on the visitor-facing donations path) |
  | HUD crosswalk page | 64 MiB | 300 s |
  | congress-legislators YAML | 16 MiB | 120 s |
  | House/Senate vote XML | 8 MiB | 60 s |
  | Voteview CSV | 32 MiB | 300 s |
  | Bill text | 16 MiB, truncated rather than rejected | 120 s |
  | Turnstile | 64 KiB | 10 s |

  Every response is closed on every path. The alert webhook's reply is never
  downloaded.
- *Parser bounds:* XML from the House Clerk and Senate LIS refuses any entity
  declaration (internal, external or parameter), which rules out
  entity-expansion attacks before ElementTree sees the document. YAML loads
  with a safe loader that also refuses aliases. Bill-text and CRS-summary HTML
  reduction is linear-time: tag patterns stop at the next `<` and trailing
  whitespace is stripped per line. The previous patterns were quadratic on
  malformed markup. Bill-text reduction runs off the event loop.
- *Migration safety:* migrations run with a 5 s `lock_timeout`. A DDL
  statement queued behind a long-held lock now fails the start, so the
  previous container stays up, instead of stalling every query on the table.
  The URL is no longer round-tripped through Alembic's ConfigParser, where a
  percent-encoded password could break. CI's `backend-migrations` job runs
  upgrade, `alembic check`, downgrade to base, then upgrade and check again
  against Postgres. That check found four indexes the models didn't declare
  (now declared) and a model module missing from `env.py`; a test now fails
  if any model module is missing.
- *Tests:* bounded reads (cap, declared length, truncation, deadline on
  stalled, silent-EOF and shutdown paths), XML entity and YAML alias refusal,
  linear HTML reduction on pathological input, body-limit middleware, pin
  consistency, migration-module coverage, and streaming/close assertions in
  every affected fetcher test.
- *Accepted residuals:* the deadline starts after headers, so a slow drip of
  headers is bounded only by the per-read timeout. If the deadline fires just
  as a connection returns to the pool, the pooled socket can be shut down and
  the next request on it fails once with a connection error. A mid-body
  `ChunkedEncodingError` from Congress.gov still counts as an ordinary
  failure, not an outage, as before.

Released to dev and production as `0dee472` (merged via #16). On dev,
`/health` reported that SHA for both frontend and backend, and a throwaway
backup to a scratch directory on the new backup image dumped, verified and
compressed the 159 MB database.

Second round, the hash lock: `backend/requirements.txt` is now the lock CI
compiled for `38c9954` (artifact digest checked on download). It holds 34
packages, every transitive one pinned with hashes. The image installs it with
`--require-hashes`, and `pip-audit --require-hashes --disable-pip` audits it
exactly as committed instead of re-resolving it. CI keeps compiling the lock
from the committed pins and warns, without failing, when a fresh compile
differs. That is informational because an index can add files to an existing
release. A test now fails, naming the package, if any lock entry loses its
hashes. Transitive packages that used to float to their newest release are
now fixed until a reviewed lock bump.

**2026-11-11 — R0: release reconciliation and hardening (CI green)**
Roadmap step 1. `dev` commit `6727148` had added regression tests without the
code they test: [CI run 42976989444](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42976989444)
failed 25 of 261 backend tests while `main` (`2f3d374`) stayed green. This
entry implements those producers, the fixes from a full security review (no
exploitable issue; 12 low-severity items) and a reliability audit.

- *Reconciled producers:* internal Basic auth compares UTF-8 bytes in constant
  time (a non-ASCII login was a 500, now a 401); webhook alerts run off the
  event loop with a timeout, no redirects and only network errors swallowed;
  every search `ILIKE` escapes `%`/`_`/`\` through one shared helper; the HUD
  crosswalk fails instead of staging a partial set when pagination exhausts
  its page cap.
- *Transactions and concurrency:* the donation ledger commits each FEC page
  with a compare-and-set on its cursor, so concurrent viewers cannot double
  count or rewind a completed ledger. Counts advance by actual inserted
  receipts, not source rows; malformed/missing/repeated cursors and truncated
  final pages retain the last committed checkpoint. PostgreSQL tests cover
  overlapping requests, duplicates and truncated pages. Bill enrichment, bill text and committee
  referrals release their database transaction before any upstream call.
  Scheduled jobs never stack (`max_instances=1`, coalesced, 15-minute misfire
  grace).
- *Data integrity:* every pipeline writes staging JSON atomically
  (temp file, fsync, rename). Full-replace normalizers (committees, committee
  meetings, ZIP districts) refuse an empty snapshot; ZIP districts also refuse
  one under half the stored table. Vote reloads keep stored positions when a re-fetch has none.
  Sponsored-legislation stubs no longer null out enriched bill fields or move
  a bill's latest action backwards. Fixed a stale read where a bill page could
  render pre-enrichment data, and enrichment now stamps `updated_at` (the ORM
  `onupdate` does not fire on `ON CONFLICT`).
- *Security:* the retired Deploy workflow is manual-dispatch only with
  read-only permissions; the tunnel token is passed by environment rather than
  command line; `requests` 2.33.1; the backend image's app user can write only
  `logs/` and `data/`; API docs are off unless `API_DOCS_ENABLED=true` and
  internal routes are excluded from the schema; frontend security headers and
  no `X-Powered-By`; Turnstile rejects tokens solved on hostnames outside
  `CORS_ORIGINS` (dummy test secrets excepted), redirects, client-error responses
  and malformed success bodies;
  report text strips C1, bidi and zero-width control characters; in-app bill
  text is fetched only over HTTPS from congress.gov/govinfo.gov with
  per-redirect checks and a 16 MB cap (truncates rather than rejects, so very
  large bills keep working); data-sourced links render only as `http(s)` URLs
  (`http` kept because some official sites still use it; the risk closed is
  `javascript:`/`data:` links).
- *Disclosure:* added [docs/security.txt](docs/security.txt) (RFC 9116) for
  Cloudflare to serve, expiring 2027-11-01.
- *Tests:* donation concurrency (unit plus PostgreSQL), bill-text fetch,
  sponsored-bill upsert integrity (PostgreSQL), staging/guards, Turnstile and
  report scrubbing, scheduler job defaults, API-doc gating, frontend link
  sanitizing (now in CI) and response-header assertions. PostgreSQL tests run
  only against CI's disposable database.
- *Deferred (see Known open items):* image digest pinning and hash-locked
  requirements; trusted-proxy CIDRs; committee-meeting history; a script/style
  CSP.

No schema migration. Validation was static in this checkout (Pylance syntax
checks, import and whitespace review). CI then passed on the pushed commit:
[run 42985536408](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42985536408)
on `dev` (`749e6e3`) and
[run 42985803997](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42985803997)
on `main` after #11 (`c080cb7`). Promotion still depends on the existing
test-environment checks.

**2026-11-11 — Proposed platform roadmap: hardening, federal breadth and history**
Added a [platform roadmap](docs/platform-roadmap.md) for review. The operator
selected a long-term catalog of every discoverable public federal dataset,
operations/accountability first, current and historical ingestion together,
then state and local coverage. Open-source development remains the immediate
model; a business API and per-seat/tenant product are future possibilities,
subject to source-specific rights and separate approval.
The plan defines dependency-ordered waves, provenance/identity rules,
source-aware freshness targets, current/history work lanes, release gates,
resource/recovery checks and explicit coverage gaps. Site-monitoring
infrastructure remains on hold. It also flags producer/test discrepancies in
the current checkout for baseline reconciliation before further releases.
This is planning documentation only: no application, infrastructure,
credentials, schema or runtime changes were made, and no local tests were run.

**2026-11-10 — Deployment recovery: shared-network service alias collision**
Production migration startup failed with database authentication errors.
The current backend and backup credentials matched; a direct connection from
the backup client to production's private database address succeeded, while
the generic `postgres` hostname reached another address on a shared deployment
network and failed. Localhost authentication used `trust`, so earlier localhost
login checks had not validated the password.
The operator disabled predefined/shared-network attachment and redeployed
production, then confirmed normal service-name database authentication,
healthy backend/frontend containers and public health returning 200. No
database volumes were deleted and no private IP was hardcoded. Updated
[README.md](README.md) to require resource-private service alias resolution
and remote authenticated checks. Dev's shared-network attachment was also
disabled. Its frontend build initially rejected the commit stamp because
source-commit availability during builds was disabled; enabling that setting
cleared the build failure. Dev's subsequent database authentication failure
was resolved by setting a fresh dev-only role password and matching deployment
value. The operator verified remote prompted authentication, then successful
no-prompt authentication from the newly deployed backup client, healthy
backend/frontend containers and authorized test-site access.
Production and dev are operational. The operator subsequently confirmed matching
health-response commit stamps and the isolated dev failure/recovery rehearsal
described below.

**2026-11-10 — Group 1: approved health/readiness scope verified**
The operator approved only health/readiness, build SHA reporting and deployment
container health checks. External uptime monitoring, stale-data alerts,
webhook work and disk thresholds remain on hold.
Preserved backend `/health` as liveness and added `/ready` with a bounded,
read-only ORM schema/access check. Added the frontend's public `/health` route
to probe backend readiness without caching and fail with 503 on upstream
failure, invalid responses or mismatched known build commits. Both Docker
images accept a validated build-time `SOURCE_COMMIT`; an unstamped build
reports an explicit null identifier. Both Compose variants now report backend
and frontend health without adding host ports or automatic restart tooling.
Added regression tests for database failures, timeout, cancellation, unknown
and invalid commits, payload validation and Compose wiring. CI now checks
readiness against isolated PostgreSQL (empty table, missing schema, bad
authentication) and exercises the built standalone frontend against a test
backend through unhealthy, mismatched and recovered states.
[Main CI run 42965709011](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42965709011)
passed on `5652b7f9d4078d4d2351aad7c60f67594a557042`. The operator confirmed
both sites report `status=ok` with frontend and backend commit identifiers
matching that SHA and their latest successful deployment records.
Stopping only the dev backend produced public HTTP 503 with
`status=unavailable`; restarting that same container restored HTTP 200,
matching commit identifiers, healthy frontend/backend containers and working
data pages. Production remained healthy throughout that targeted rehearsal.
An earlier stop attempt disrupted the dev tunnel and returned Cloudflare 1033;
the stack was restored before the successful backend-only rehearsal.
The approved Group 1 scope is complete; additional monitoring remains on hold.
**Pending:** commit and promote the deployment-recovery documentation updates.
No local application or tests were run; no migrations are required.

**2026-11-10 — Group 0: credential rotation and operational release gates verified**
GitHub confirmed the backup folder fix was merged through PR #4.
[Main CI run 42958859237](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42958859237)
passed on `1e6867429226f395c31eaee369ef64314977cee5`; the operator confirmed
that exact SHA in the production deployment. Production uses the PaaS Compose
file with backups enabled; a blank scheduler setting uses its enabled default.
The legacy Deploy workflow remains disabled, and the operator removed the
old VM runner from GitHub. The test resource uses the PaaS Compose file with
scheduled refreshes and backups explicitly disabled. The backup and restore
baseline is accepted; recurring rehearsals continue separately.
Updated [README.md](README.md) to reflect the live container backup service
and record credential rotation and release gates. Updated [.env.example](.env.example)
with the current deployment settings and removed the obsolete claim that
regenerating secrets and rerunning pipelines recovers an existing deployment.
In particular, changing `POSTGRES_PASSWORD` alone does not rotate the role
password in an initialized database volume.
The operator confirmed rotation and verification of Congress.gov, FEC, HUD,
Turnstile and notification webhook credentials. Production's previously reused
database password was then changed on the `govmap` role using a hidden prompt,
verified with a TCP login, and updated in the deployment settings and vault.
After redeploy, the operator confirmed application operation and a fresh
authenticated connection from the backup service. Dev already has a separate
rotated database password. The production tunnel is environment-specific;
no inherited tunnel or internal-operations credential was reported.
**Pending:** promote these documentation changes through CI. Old VM deletion
remains gated on the retention period ending no earlier than 2026-12-09 and
operator approval. The next unattended backup heartbeat and recurring recovery
checks remain operational follow-ups, not claims established by a manual run.

**2026-11-10 — Group 0: backup service moved into the Compose stack (live on production)**
The nightly bundle now has a `backup` service in
[docker-compose.PaaS.yml](docker-compose.PaaS.yml), built from
[backup/](backup/), so backups are versioned and deployed with the app instead
of relying on a root host script with Docker socket access. It connects to
`postgres` by service name with PostgreSQL 16 client tools, verifies the dump
with `pg_restore --list`, archives logs from a read-only log mount, and
publishes atomically under a lock. The entrypoint starts as root only to
adopt the host directory Docker creates on first deploy, then drops to uid 70
with no capabilities; the container has a read-only root filesystem and
`no-new-privileges`. Deployment configuration and secrets are no longer
bundled; they stay in the operator's vault.
Enabling it needs only environment settings in the deployment platform
(`BACKUP_ENABLED=true`, `BACKUP_TARGET`, `BACKUP_HEARTBEAT_URL`); no shell
setup. Runs write to `backups/` in the resource's own directory on the host
(a relative bind source, because the deployment platform rejects variables
in volume sources) and fail without a
heartbeat if the target is missing or the directory is non-empty and owned
by anyone else. On the first production deploy the platform pre-created the
folder as its SSH user, which the original root-only adoption rule refused
(failing closed, no heartbeat); the entrypoint now also adopts an empty
folder.
It idles unless enabled (test environments stay disabled), runs daily at
`BACKUP_TIME_UTC`, and catches up on start only when the bundle is missing or
at least 24 hours old. The host timer's script, systemd units and their tests
were removed from the repository; the guide lists the commands to remove an
installed copy. Tests cover the destination checks, entrypoint privilege
drop, failure paths, heartbeat handling and scheduler. CI passed, and
production is enabled: the operator confirmed bundles are being written and
the off-site copy now reads only the `backups/` folder. The installed host
timer, its script and environment file were removed from the server.
An operator-run off-site restore rehearsal of the production container bundle
created at `2026-11-11T04:24:54Z` passed `CHECKSUMS_OK`, `REQUIRED_FILES_OK`
and `RESTORE_OK` in an isolated PostgreSQL 16 container. The restored revision
was `0013`, with 539 members, 19,512 bills, 290 votes and 46,012 ZIP-district
rows. The scratch container and extracted files were removed.
**Pending:** confirming both off-site destinations and retention of earlier
versions before deleting the old local host bundle.

**2026-11-10 — Private deployment references (verification pending)**
The operator removed the environment-specific recovery guide and renamed the
backup utilities. A provider-neutral [backup service guide](docs/backup-service.md)
describes their operation without private host details. Repository references
and tests now use the current names, and the deployment Compose file has a
generic name. Before deploying a revision that contains the renamed Compose
file, update each resource's Compose path after the revision is available on
its branch. No running service was changed.

The updated daily script names its configuration copy `deployment-config/`
and its manifest field `deployment_config`; existing bundles and the installed
script are unchanged. The database dump name and published archive path are
unchanged, and existing bundles retain their own restore notes. Check any
external tooling that expects the earlier configuration names. The revised
script also copies the contents of a symlinked configuration root instead of
archiving only the link; nested symlinks are still preserved, not followed.
CI and a supervised backup and restore rehearsal are required before
installing this script on the server.

**2026-11-10 — Group 0: backup heartbeat and retirement of the old VM backup scripts**
The daily bundle script gained an optional `GOVMAP_HEARTBEAT_URL`. The URL is
requested only after a bundle is published. It must be `https`, and it is
passed to curl on stdin so its token stays out of the process list. A failed
ping warns but keeps the new bundle; the monitor alerts on the missing ping.
Removed the old VM's original Compose backup scripts (`backup-database.sh`,
`backup-govmap.sh`, `duplicati-database-hook.sh`, `restore-database.sh`) and
their tests. The current same-named database exporter is a different utility.
`deploy.sh`, `deploy.yml` and `docker-compose.yml` remain legacy VM tooling
until the VM is deleted. The operator enabled the
nightly timer and reported Duplicati copying the bundle to both destinations.
[CI run 42938994029](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42938994029)
passed on `953d6a1`, including the backend tests and frontend build and audit.
The operator installed the updated script on the production host; a manual
service run exited zero and Healthchecks received its ping. The operator
subsequently replaced the check, updated the server's URL, confirmed the new ping and
received the email integration's test notification. Notification delivery is
verified; an actual missed-heartbeat transition has not been rehearsed.
On 2026-11-11 UTC, the operator restored a bundle from one Duplicati off-site
destination into a private directory on the production host. Its recorded
checksums passed; the manifest identified the production resource, creation time
`2026-11-10T23:41:01Z` and revision `0013`. A PostgreSQL restore from that
retrieved copy and an independent restore from the second destination have
not been performed; the operator chose to move on after checking one copy.
The restored archive and its extracted temporary copy were subsequently
removed.
The environment-specific recovery guide was subsequently removed.
Pending: rotate any credentials carried over from the old VM and merge to
`main`. Keep the old VM powered off for its 30-day retention period, then
delete it only with operator approval. Credential rotation need not wait for
VM deletion.

**2026-11-10 — Daily GovMap recovery bundle for Duplicati**
The operator chose a simpler routine: one compressed, root-only bundle per day
in a dedicated server directory. Duplicati copies it with its own encryption
and keeps the version history. Daily backups no longer use age. Added
the utility now at `scripts/backup-daily.sh` and a systemd service/timer in
`scripts/systemd/`. Each run makes a consistent `pg_dump`, checks it with
`pg_restore --list`, and adds backend logs, an optional copy of the PaaS
deployment directory, a manifest with the Alembic revision, checksums, and
restore notes. It replaces yesterday's bundle only after the new one is
verified; any failure keeps the old one. Synthetic tests cover the contents,
replacement, ambiguous or missing containers, and dump, verification and log
failures. [CI run 42922242786](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42922242786)
passed on `1353642`. A manual dev run passed its checksums and restored into a
scratch database matching dev (revision `0013`, 539 members, 19,489 bills, 283
votes, 46,012 ZIP rows). The script and units were then installed on the
server. One production run through the systemd service passed its checksums
and restored into a scratch database in the dev Postgres container, matching
live production: `0013`, 539 members, 19,512 bills, 289 votes and 46,012 ZIP
rows. Both scratch databases and the rehearsal folder were removed, along
with the temporary transfer copies and the unused SSH key. The earlier
age-encrypted production dump and its recovery identity are retained.
The operator subsequently confirmed the nightly timer and encrypted Duplicati
copies to both off-site destinations. Heartbeat installation and notification
delivery and the checksum verification of one restored Duplicati copy are
recorded in the Group 0 entry above.

**2026-11-09 — PaaS-aware encrypted database backup utility (production decryption checked)**
Added the utility now at `scripts/backup-database.sh` for an explicitly selected
production resource. It requires exactly one running matching Postgres
container, verifies readiness, streams a custom-format `pg_dump` through `age`,
and publishes the complete encrypted result without replacing prior files.
It does not back up the raw live Postgres volume, install a timer, or modify the
source database. Synthetic failure-path tests were added for missing or
ambiguous containers, readiness, dump and encryption failures. No local tests
were run. [CI run 42711965941](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42711965941)
passed on `7cc0abe1f3bf228a7d2cedd2c40d41897818d4fc`; the backup tests use
mocked Docker and `age`, not a real database or encryption. A supervised
development run produced an encrypted dump, which was decrypted with a
temporary test identity and restored into a separate development scratch
database. Both databases reported revision `0013`, 539 members, 19,489 bills,
283 votes and 46,012 ZIP rows.
The operator then removed the scratch database and temporary test key and dump.
A supervised production run later produced an encrypted dump. A transferred
copy matched the original checksum and decrypted completely with an off-server
identity. The production dump has not yet been restored into PostgreSQL;
Duplicati inclusion, copies to both off-site destinations, automation and
full recovery on a separate machine remain unverified.

**2026-11-09 — PaaS test verification and scheduler-enabled release**
The replacement `dev` resource restored a production snapshot into its own
database: revision `0013`, 539 members, 19,489 bills and 46,012 ZIP rows.
The test backend logged scheduled refreshes disabled, and an internal
frontend `/api/summary` check returned 200. Signed-out site and API requests
redirected to Cloudflare Access; the operator confirmed authorized access
and displayed data. The old dev resource remains stopped.

The scheduler-switch changes were merged to `main` as
`118e1ab3fbd01451b5574cc406f8948f813c151c`, which passed
[CI run 42704119369](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42704119369).
The operator reported deploying the merged branch to production; the actual
PaaS deployment SHA still needs to be matched to the CI-tested commit.
After that deployment, the production backend showed `SCHEDULER_ENABLED=true`
and logged eight scheduled jobs immediately after startup. This verifies
registration, not subsequent job completion.

GitHub reports the legacy Deploy workflow disabled and Lint active. The
operator reported the old VM powered off and no legacy agents running.
Post-deployment source freshness, automated off-server backups, recurring
restore rehearsals and alert delivery remain to be verified. See the
[README deployment record](README.md#production-deployment).
The selected backup direction is a daily consistent database backup in a
dedicated server directory, copied with application recovery materials by
Duplicati to two off-server destinations. It is not yet configured or tested.

**2026-11-09 — Isolated snapshot test setup (initial preparation checkpoint)**
The approved replacement test environment is a fresh PaaS resource with
a production database snapshot, independent volumes/network/credentials,
scheduled refreshes off, and Cloudflare Access on `dev.govmap.us`. Preserve
the old dev resource stopped for recovery; do not delete its data or branch
history. `SCHEDULER_ENABLED` now defaults to `true` and is passed through both
Compose files; setting it to `false` skips scheduler startup and shutdown
and logs the disabled state. It does not disable manual refreshes or
request-triggered fetches. Regression tests cover the default, environment
parsing, invalid input and both lifespan modes, including exceptional exit.
No tests were run locally; this checkpoint required green CI on the exact
test release before deployment. Production had not yet been redeployed at
this point; the later verification is recorded above.

**2026-11-09 — PaaS production cutover and recovery verification**
Production is live at `https://govmap.us` on the `main` PaaS resource,
using the environment's own `govmap-prod` tunnel and private backend/Postgres.
The final old-VM database was restored and checked before cutover. A fresh
encrypted production backup subsequently passed a scratch-database restore:
revision `0013`, 539 members, 19,489 bills and 46,012 ZIP-to-district rows.
The operator confirmed backup safety; transferred-copy checksums and
recoverable decryption credentials remain operational requirements.
Post-redeploy bills, votes, backfill and manual HUD refreshes recorded `ok`;
zero unenriched bills explain backfill's zero work. At that checkpoint,
daily-source checks, isolated test-environment verification, automated backups
and old-VM retirement remained pending, and the old backend was stopped. See the
[README deployment record](README.md#production-deployment) for topology,
configuration, recovery evidence and the remaining retirement gates.

**2026-11-09 — Production readiness: audit fix, lint fix, PaaS Compose (lockfile validated)**
CI on `4e30c04` (the push of the 2026-11-08 work) passed backend lint and
tests but failed frontend lint and the audit gate; build/typecheck were skipped.
- Audit: 8 moderate findings, all one advisory
  ([GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249),
  minimatch globparts DoS) reached via
  `@typescript-eslint/typescript-estree@8.72.1` → `minimatch@10.2.6`
  (lint tooling, dev-only). npm's suggested fix was a downgrade to
  `eslint-config-next@15`, which was rejected. A scoped `overrides` entry pins
  only that consumer's `minimatch` to 11.0.5 (patched); other ESLint packages keep
  their separate `minimatch@3`. The pin was later raised to 11.0.10 after
  11.0.5 was flagged high by
  [GHSA-cf2h-pxjq-68xw](https://github.com/advisories/GHSA-cf2h-pxjq-68xw)
  (quadratic wildcard compile, `>=11.0.0 <=11.0.6`), plus two moderates
  ([GHSA-c859-jr93-m5j4](https://github.com/advisories/GHSA-c859-jr93-m5j4),
  [GHSA-hqmv-qgp3-jx75](https://github.com/advisories/GHSA-hqmv-qgp3-jx75),
  both `<=11.0.7`); 11.0.10 has identical dependencies and engines.
  This is a major-version bump for that consumer,
  so passing lint in CI is the compatibility evidence. Remove the
  override once typescript-eslint depends on a patched release.
- Lint: `app/account/page.tsx` used `<a href="/">` for internal navigation;
  now `next/link`. The follow-up run (`d0932b5`) passed the audit gate and
  still failed on another error:
  `components/UsMap.tsx` wrote `zoomRef.current` during render
  (`react-hooks/refs`). It's now synced in a `useLayoutEffect` keyed on
  `zoom`; the ref is only read by event handlers and effects, which run
  after that sync, so tween start points are unchanged. The remaining
  `set-state-in-effect` items are warnings by design (see 2026-11-08).
- The deployment Compose configuration (now `docker-compose.PaaS.yml`) was
  added to `main` after being developed on `dev`. Root-only topology: only
  the frontend is published through that environment's own tunnel. `NEXT_PUBLIC_API_URL`
  defaults to `http://backend:8000`, so the build-time `/api/*` rewrite
  targets the private backend instead of the retired `api.govmap.us`. CORS
  defaults to `https://govmap.us`. Each environment (dev/production) is a
  separate PaaS resource with its own database, volumes and tunnel token.
- CI on `bc5c4c2` passed backend lint/tests, frontend lint, Next type generation,
  TypeScript checking, the production build and the dependency audit
  ([run 42603854918](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42603854918)).
  Its generated lockfile matches the frontend manifest and resolves the scoped
  minimatch override to 11.0.5; all 448 packages resolve from
  `registry.npmjs.org`.
- `frontend/package-lock.json` is now committed from that run's CI artifact
  (byte-identical, so integrity hashes are unchanged). The Dockerfile's
  `npm ci` requires it. CI on `e1e082a` subsequently passed with the committed
  lockfile, including the `npm ci` install, lint/tests, typecheck, production
  build and audit
  ([run 42605361712](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42605361712)).

**2026-11-08 — Vote source repair and frontend platform upgrade (CI pending)**
The first deploy after the refresh bounds (`8630cad`) finished on time, but the
refresh was unhealthy: bills `partial`, and votes failed in both chambers.

Bills: Congress.gov read timeouts tripped the new outage breaker as designed
(9 staged, 6 failed, 235 not attempted, recorded `partial`). The cause is still
unknown; no code change in this entry.

House votes: the observed missing `roll999.xml` request returned
`<xml>Error sanitizing file "roll999.xml"…</xml>` rather than a roll-call
document. The production probes treated it as HTTP success. `_exists` only checked the
status code, so the max-roll binary search settled on 999 and every fetched
roll parsed to nothing ("no house votes parsed (year 2026, top roll 999)").
`_exists` now streams the first 1 KB and requires a `<rollcall-vote` root.
Only a definite missing-file response counts as absence. Timeouts, blocks,
and unexpected responses at any probe raise instead of silently truncating
the discovered range. A failed/mismatched detail prevents publication of
the batch, preserving the previous staging.

Senate votes: the production menu request returned HTTP 403, also reproduced
by a read-only fetch. This establishes refusal of those requests, not a
site-wide policy against every non-browser client. The blocking rule and its
cause are unknown. Changes:
- `senate_lis_votes` now fails with a clear error on a non-200, unparseable or
  non-`vote_summary` menu, invalid menu entries, or any failed/mismatched
  selected detail. A partially successful official pull also triggers fallback.
- `refresh_votes` falls back to a new `voteview_senate_votes` pipeline only when
  the official pull raises. Source:
  [Voteview](https://voteview.com/) (Lewis, Poole, Rosenthal, Boche, Rudkin,
  Sonnet, *Voteview: Congressional Roll-Call Votes Database*), per-Congress
  `S{c}_rollcalls/members/votes.csv`.
- Voteview carries Bioguide IDs, so positions join `members` directly.
  `clerk_rollnumber` is the official Senate vote number, so vote IDs
  (`s{congress}-{session}-{roll}`) are the same as LIS IDs. A later official
  pull overwrites the same rows.
- `source_url` points to the Voteview votes dataset; attribution persists
  through the existing database/API field without a migration. The vote page
  labels it "Voteview Data", not "Official Record", and discloses the fallback.
  Each staged vote also carries `provenance: "voteview"`.
- Cast codes: paired and announced votes (2–5) and 9 stage as Not Voting,
  matching the official tally. 0 (not a member) is skipped. Totals are
  recomputed from positions. Malformed CSV, conflicting identifiers, duplicate
  member positions, unknown cast codes, missing Bioguide mappings, missing
  positions, and inconsistent tallies reject the batch before publication.
  No name-based identity matching is attempted.
- Fallback runs record `partial`, never advance the official `last_success`,
  and do not produce an all-sources-ok CLI result. Voteview explicitly excludes
  quorum calls and vacated votes; its freshness relative to the official feed
  is unverified. A cached download is not evidence of fresh government data.
- The normalizer reads only chambers that succeeded in the current refresh;
  failed chambers' old staging is not replayed. Degraded/failed vote sources
  are not retried as a whole batch by the deploy refresh runner.
- The CSVs are re-downloaded at most every `VOTEVIEW_MIN_REFETCH_HOURS`
  (default 6), because the scheduler runs votes every 30 minutes.
- Staging reuse validates the complete payload, identifiers and totals.
  Publication uses a unique temporary file followed by atomic replacement.

Frontend platform: the attached CI install reported 11 vulnerabilities
(1 critical, 4 high, 6 moderate), without a detailed dependency-tree report.
The [Image Optimizer advisory](https://github.com/vercel/next.js/security/advisories/GHSA-2464-fhr4-w9xw)
includes the previous Next 14.2.35 version; `images.unoptimized` limits exposure
to that path but does not remediate other advisories. The
[November security release](https://nextjs.org/blog/november-2026-security-release)
identifies Next 16.4.5 as patched. Published package versions/peer metadata
were checked, not installed or audited locally. Node 20 reached end-of-life
on 2026-04-30; the approved runtime is Node 24.

Versions:

| Package | From | To |
| --- | --- | --- |
| `next`, `eslint-config-next` | 14.2.35 | 16.4.5 (November 2026 security release) |
| `react`, `react-dom` | 18.3.1 | 19.3.1 |
| `eslint` | 8.57.0 | 9.39.5 |
| `postcss` | 8.4.39 | 8.5.32 |
| `typescript` | 5.5.3 | 5.9.3 |

`tailwindcss` (3.x), `autoprefixer` and `@types/*` also moved to current
releases.

Code and config changes:
- The six dynamic pages await `params`/`searchParams`, which Next 16 requires.
- `<html>` gets `data-scroll-behavior="smooth"`, which keeps the instant
  scroll-to-top on navigation.
- `next lint` (removed in Next 16) is replaced by `eslint .` with
  `frontend/eslint.config.mjs`.
- Node 24 in the Dockerfile, CI and the README.

CI (`lint.yml`):
- read-only token
- full `npm audit` gate, including development dependencies and lower
  severities; audit errors are not ignored
- route type generation, TypeScript checking and a `next build` gate
- SHA-labeled lockfile and audit-report artifacts, retained even on failure

The manual `Frontend lockfile` workflow resolves and validates a lockfile.
The `dev` Lint job also supplies the artifact before manual dispatch is
available on the default branch. The Dockerfile now requires the committed
lockfile and uses `npm ci`; there is no production install fallback.

Regression cases are in `backend/tests/test_vote_pipelines.py`. Nothing in this
entry has been run on this static checkout. Added an orchestration-to-normalizer
test with real pipeline/normalizer logic and fake HTTP/DB I/O, covering the
Senate 403 fallback, source attribution and exclusion of failed-chamber staging.
This is not a real database integration test. The latest inspected GitHub CI
still tested `8630cad`, not these changes; no green audit/build/vote-test result
is established for this upgrade.

Open:
- Commit the lockfile from the workflow artifact.
- Obtain green CI on the exact locked commit before promotion or Group 1.
- The obsolete `.eslintrc.json` was removed. Only `set-state-in-effect`
  remains a warning for existing effect-driven loading resets; other
  recommended React rules keep their upstream severities.
- ESLint 9.39.5 is also end-of-life. It is retained for the React/import
  plugins' declared ESLint <=9 peer compatibility, not claimed as supported.
  Do not force ESLint 10 past peer requirements.
- Find the Congress.gov timeout cause.
- Watch for senate.gov accepting requests again (the official pull is always tried
  first).

**2026-11-08 — Bounded deploy refresh during Congress.gov outages (CI pending)**
[Deploy run 65](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42450393617)
took 2h12m (earlier deploys took 2–5 min). Congress.gov answered almost every
bill request with a 30s read timeout. The bills loop had no deadline and no
outage stop, so it paid one timeout per bill. It staged 69 of 250 bills and
still recorded `ok`. If every bill had failed, the refresh would have retried
the whole pull up to three times, and the job had no timeout of its own
(GitHub's default is 6h). House and Senate votes failed separately in that run
(no House votes parsed; the Senate menu returned HTTP 403). The deploy only
printed a warning for that.

Fix:
- A Congress.gov timeout or connection failure now raises
  `UpstreamUnavailableError` (`app/services/upstream.py`) at once, without
  retrying.
- `app/pipelines/batch.py` adds `OutageBreaker`, which stops a loop after
  `CONGRESS_MAX_CONSECUTIVE_FAILURES` consecutive outage errors (default 5), and
  `BatchResult`.
- The bills, sponsored-legislation and backfill loops use the breaker. The bills
  pull also has a `CONGRESS_GOV_BILLS_MAX_SECONDS` budget (default 600).
- These pulls stage what they fetched before stopping (safe because they
  upsert), and the refresh records them as `partial`, so `last_success` stays
  honest.
- Committee meetings full-replace their table. They now refuse to stage after a
  failed chamber list, a tripped breaker, or more than 10% failed items. The
  previous code wiped a chamber's meetings when its list call failed.
- `_run_with_retry` no longer retries upstream outages or exhausted request
  budgets.
- Visitor-triggered bill enrichment stays fail-soft.
- `scripts/deploy.sh` caps the deploy refresh at 15m inside the container
  (`GOVMAP_REFRESH_TIMEOUT`). `deploy.yml` sets `timeout-minutes: 30`.

Because the runner executes the copy of `deploy.sh` already on disk, the
in-container cap takes effect on the deploy after the one that ships it. The
job timeout and the pipeline bounds apply immediately. Regression cases are in
`backend/tests/test_upstream_outages.py`; they have not been run on this static
checkout.

Open: the root cause of the timeouts (Congress.gov slowness vs. runner network)
is unknown. The votes loops have no breaker yet, and the Senate 403 and the
House parse failure need their own fix. The bills, backfill and deploy pulls
together approach the 5,000/h Congress.gov key limit, so an incremental
`fromDateTime` bill pull should replace the 250-bill re-pull.

**2026-11-08 — Group 0 baseline and recovery tooling (verification pending)**
GitHub Actions reported successful backend tests/lint and frontend lint/type
checking for commit `f6b0d8f85e981052280349882320b54093c15e7b` in
[Lint run 72](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42450393548);
the [deployment run](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42450393617)
for that trigger also reported success. The deployment script fetches `main`,
so the running SHA is not established by the trigger SHA alone. GitHub's branch
listing reported `main` as unprotected; separate rulesets were not checked.
At that checkpoint, the operator reported that no backups were in place.
Production migration revision, pipeline freshness, and proxy trust were
unverified.

Added inert operator tooling for an age-encrypted GovMap archive, an encrypted
database dump and required Duplicati pre-backup hook, and an empty-target
database restore. The archive includes `.env`, repository files, and the
persistent log volume. At that checkpoint, nothing had been scheduled or
installed, and no backup or restore had been performed. Synthetic regression
cases were added but not run on this static checkout; CI and a real isolated
restore rehearsal are still required.
Group 0 remained blocked at that checkpoint until a separate backup and
restore were verified; later recovery evidence is recorded above. Pipeline
status currently lives in PostgreSQL; the JSON reference in
`AGENTS.md` and the earlier Group 3 plan need reconciliation before changing
that contract.

**2026-11-07 — Pre-expansion security guardrails (production verification pending)**
Exact parsed-origin checks replace prefix matching on bug reports. Forwarded
client addresses are ignored unless the socket peer belongs to explicitly
configured trusted proxy CIDRs; Uvicorn proxy rewriting is disabled in the
container. Reports have bounded per-IP and global hourly limits without
clearing active buckets. Shared process-local Congress.gov/OpenFEC/bill-text
request budgets cover retries and refresh jobs, with bounded on-demand worker
admission and explicit HTTP 503 + `Retry-After` on exhaustion. Capacity failures
are not swallowed by enrichment/pipeline fallbacks; optional frontend bill-text
and referral sections show unavailable notices. Donation cache creation rejects
unknown members and invalid cycles. Settings are wired through Compose and the
environment examples; operational limits and proxy prerequisites are documented
in [docs/logs-and-bug-reports.md](docs/logs-and-bug-reports.md).
Regression tests were added for origin spoofing, proxy trust, report quotas,
outbound concurrency/retries, cancellation and capacity responses. Tests,
linters and builds were not run on this static checkout. The later
[Lint run 72](https://github.com/esotericlabs-connor/govmap.us/actions/runs/42450393548)
passed backend tests/lint and frontend lint/type checking for commit
`f6b0d8f85e981052280349882320b54093c15e7b`; it did not establish the running
SHA or verify production ingress configuration.
These changes do not resolve the remaining roster/snapshot/paging integrity
and release-gating findings.

**2026-09-29 — Pre-expansion hardening: Next.js security patch + normalization test harness**
Bug/error cleanup pass before adding new data sources. **Security:** bumped `next` (and `eslint-config-next`) from **14.2.5 → 14.2.35** (`frontend/package.json`) — the latest stable 14.2.x, closing the advisories that affect 14.2.5 including the CVE-2025-29927 middleware auth-bypass, plus SSRF, cache-poisoning, and DoS fixes; no major-version jump, and there's no lockfile + the Dockerfile uses `npm install` (not `npm ci`), so the version bump alone is sufficient. **First tests in the repo:** a pytest harness (`backend/tests/`, `backend/pytest.ini`, `backend/requirements-dev.txt`) covering the pure Layer-2 normalization logic — exactly where AGENTS.md says a silent regression corrupts data. `test_dates` pins the shared ISO-8601 `normalize_date`/`normalize_datetime` (fail-soft, Z-tolerant); `test_member_schema` locks in the term-resilience validator behind the "Vacant / no data" seat bug (drop only malformed terms, keep the sitting member's current seat, reject a wholly-broken record, allow a null-party current term); `test_member_normalize` covers chamber/district mapping, the `served_since` contiguity walk (gap + chamber-switch breaks), party backfill, and the FEC-ids-as-array rule; `test_crosswalk` guards the Bioguide→LIS/FEC/… join backbone; `test_congress_helpers` the D/R/I party bucket. Tests import the pure helpers only (the async engine is connection-lazy, so no Postgres needed to collect/run). Wired into CI as a `backend-tests` job in `.github/workflows/lint.yml` (`pip install -r requirements.txt -r requirements-dev.txt` → `pytest -q`).

**2026-08-18 — Site-wide member blade + in-place donations ledger + same-origin browser API (mobile fixes)**
Three frontend increments that had shipped but weren't logged, plus the mobile-hardening pass that closes them out. **Member profile blade:** every member link across the site now opens a right-side slide-in profile instead of a full navigation (`components/MemberBlade.tsx`, portaled to `<body>` so no ancestor `backdrop-filter` clips a `fixed` panel; provider `lib/member-blade.tsx`). URL sync uses the **History API** (`?member=<id>` push/replace + a `popstate` listener), **not** `router.push`, so opening the blade doesn't re-run the underlying route's server components (no map refetch/blink). `components/MemberLink.tsx` renders a real `<a href="/members/{id}">` (SEO; right/middle/⌘-click fall through to normal nav) but intercepts plain left-click → open blade; wired into every member link (map card, search, ZIP lookup, roster, bill sponsor/cosponsors, committee rosters, vote positions). `components/MemberProfileBody.tsx` is the shared render (`variant: "page" | "blade"`), so the standalone `/members/[bioguide]` page (kept for SEO/deep-links) and the blade share one presentation. **In-place donations ledger:** `components/DonationsLedger.tsx` owns term/sort/offset/data client-side and refetches the list in place — header/search/sort stay mounted, previous rows dim while the next page loads (debounced search, monotonic `reqId` guard against out-of-order responses, fail-soft keeps the last good page), replacing the old keyed-`<Suspense>` that remounted the whole subtree (and the search input) on every keystroke. **Same-origin browser API + mobile fixes:** browser calls to `https://api.govmap.us` failed on mobile (cross-origin request blocked/unreachable from the device; and when the build-time `NEXT_PUBLIC_API_URL` wasn't baked, `publicApiBase` fell back to `localhost:8000` — fine next to a dev backend, dead + mixed-content on a phone) → the map info card read "—", the blade said "couldn't be loaded", and ZIP lookup did nothing. Fix: `publicApiBase` is now `""` (relative `/api/...`) and a `next.config.mjs` `rewrites()` proxies `/api/:path*` to the backend **server-side** (`API_INTERNAL_URL ?? NEXT_PUBLIC_API_URL ?? localhost:8000`); every browser fetch is now same-origin, so the client no longer depends on the `api.` host being reachable/unblocked and CORS drops out of the browser path (SSR via `serverApiBase` unchanged). Also: `FinanceCard` gained a `compact` prop (the blade renders `$2.5M`-style abbreviated topline tiles that were overflowing the 520px blade at the `sm:grid-cols-4` breakpoint; the full page keeps exact figures), and the blade's "Open full page ↗" affordance is now desktop-only (`hidden md:inline`) — on mobile the blade is the whole experience.

**2026-07-26 — Committee meetings (Congress.gov `/committee-meeting`)**
`committee_meetings` table (0012; keyed `(event_id, committee_id)` so a meeting shared by a full committee and its subcommittee shows under both). `congress_committee_meetings.py` pulls the Congress.gov `/committee-meeting` list for the current Congress (full-replace per run — meetings churn and canceled ones drop) → staging; `normalize/committee_meetings.py` upserts. **Surfaced through the existing committee detail endpoint** (`/api/committees/{id}` → `upcoming_meetings` / `recent_meetings`, split by `meeting_datetime` vs now), so no new router — the three-layer contract's API layer is the committees router. Registered in `refresh.py` (`EXTRA_REFRESHERS`) + a scheduler cadence. **0013 (2026-07-26)** widened `event_id`/`meeting_type`/`meeting_status` after a longer-than-`VARCHAR(20)` value raised `StringDataRightTruncationError` and — because the load is a single-transaction full replace — dropped *every* meeting for that run.

**2026-07-24 — On-demand bill enrichment + in-app full text**
`bills.enriched_at` (0011, indexed) distinguishes fully-enriched bills (actions + cosponsors + CRS summary + text link) from the ~17k title-only "index" stubs the sponsored-legislation pipeline creates. `bill_text` caches the full legislative text (reduced to plain text — no `dangerouslySetInnerHTML`) for in-platform rendering. Both are populated at request time by `app/services/bill_enrich.py`: first view of an un-enriched bill triggers a lazy fetch (detail + actions + cosponsors + summary + text), and a **rolling backfill** (`refresh_backfill_bills` in `EXTRA_REFRESHERS`) walks the NULL-`enriched_at` rows to widen coverage past the pull cap toward the full corpus. Fail-soft — a missing key or network error doesn't block the page.

**2026-07-24 — Itemized donations ledger (Increment 4b) + finance Form 3 breakdown**
**Finance breakdown (0009):** widened `member_finance` from the impoverished `/candidates/totals` aggregate to the full `/candidate/{id}/totals` Form 3 line items — combined individual total, the itemized-vs-unitemized (large-vs-small-dollar) split, party money, transfers, self-funding, loans, other receipts, operating expenditures, refunds. `FinanceCard` gained the receipts-source breakdown bar + a grassroots (< $200) vs large-donor split. **Itemized donations (0010):** `contributions` caches individual FEC Schedule A receipts (≥ $200) pulled **on demand** as visitors browse a member's ledger — the full corpus (200k+ rows per big committee) is too large to mirror, so rows are fetched + cached lazily, keyed by the FEC transaction `sub_id`; `donation_fetch` holds the keyset cursor + progress per `(member, cycle)` so paging resumes where it left off. Populated at request time by `app/services/donations.py` (requires `FEC_API_KEY`; fail-soft without it), served by `routers/donations.py` → the `/donations` page + `DonationsLedger`. This is the "named top donors" step flagged as next in Increment 4a — **note it's on-demand, not a mirrored bulk pipeline**, so there's no scheduled refresher; the ledger fills in as members are viewed.

**2026-07-24 — UI redesign pass (Gemini) + Claude finalize**
Second Gemini polish loop ([[gemini-division-of-labor]]) — a full visual system pass: a warm-neutral palette (`slate-warm`), refined `shadow-card`/`-hover`, new keyframes (`slide-down-and-fade`, `ring`), an animated seat-chart with a floating tooltip + ZIP-highlight ring, sticky glassy header with an animated chamber-tab glider (`ChamberTabs`), streaming detail pages (`<Suspense>` + `PageSkeleton`), and restyled hero/cards throughout. **Gemini respected the guardrails**: no backend/`lib/api.ts`/`package.json` edits, no new deps, no external requests (fonts stay build-time `next/font`), server/client boundaries intact, no invented API fields. **Claude finalize pass fixed:** a self-referential CSS var in the cartogram (`--color-govblue: var(--color-govblue)` — it would have invalidated the var that `FinanceCard` relies on) + its now-dead `FILL`/`useEffect`; missing `slate-warm-700/800` shades (used but undefined); a duplicate `DetailKit` import; slimmed `PageSkeleton` so it doesn't nest a second `<main>`/back-link inside detail pages. **Also built the two missing index pages** (`/bills`, `/votes`) that Gemini added to the header nav — server components over the existing `/api/bills` + `/api/votes` list endpoints — and pointed the bill/vote detail back-links at them. Lesson holds: the finalize pass owns reconciling anything Gemini couldn't verify against the running stack.

**2026-07-24 — Bill summaries + full text ("what this bill does")**
Every enriched bill now carries the official **CRS summary** (Congress.gov `/summaries`, HTML stripped to plain text in the normalizer — no `dangerouslySetInnerHTML`) and a link to the latest **full-text version** (`/text`, preferring Formatted Text → PDF → any). Schema 0008 adds `bills.summary`/`summary_date`/`text_url`/`text_version` (distinct from the reserved LLM `summary_plain_english`); `congress_gov_bills` fetches 2 more sub-resources per bill (~5 calls/bill now) and the normalizer keeps the most recent of each. The bill detail page gains a "What this bill does" section (plain-English summary + a "Read the full text ↗" button). Coverage tracks the enriched-bills set (the most-recently-updated N); `member_sponsored` index rows show it once they cycle through enrichment. **Next for bills:** widen enrichment past the current cap toward the full corpus.

**2026-07-24 — Finance hardening + coverage; ruff pinned; ZIP self-discovery; Mastodon**
Post-deploy fixes from the finance rollout. **FEC key wiring:** `FEC_API_KEY` (+ `FEC_CYCLE`) added to the backend `environment:` block in `docker-compose.yml` — a value in `.env` alone is only used for `${...}` substitution and never reached the container (same mechanism as `CONGRESS_GOV_API_KEY`). **Rate limits:** the per-member `/candidate/{id}/totals` design (~537 calls) blew past api.data.gov's ~1000/hr, so only ~30% loaded; rewrote `fec_finance` to the **bulk** `/candidates/totals` endpoint (a handful of paginated calls per chamber). **Coverage:** a single cycle only lists candidates running *that* cycle, so ~2/3 of senators were missing — now sweeps `_CYCLE_SPAN` cycles (newest-first, first row wins) so every Senate class + the House is covered. **Deploy hot path:** `refresh` (deploy step) runs CORE only (`members`, `bills`, `votes`); `sponsored_bills`/`finance`/`zip_districts` moved to `EXTRA_REFRESHERS` (scheduler + `python -m app.pipelines.refresh <name>|all`). **Lint:** added `backend/ruff.toml` (deterministic `select = [E,F,UP,B]`, ignore `B008`, exclude `migrations/`) because CI's unpinned ruff kept turning red on default-ruleset drift; fixed one real UP017 (`datetime.UTC`). **ZIP:** `zip_crosswalk` now discovers its file from the Census directory listing (the hard-coded name 404'd). **Frontend:** dropped the X/Twitter social link, added Mastodon (`site-config` + a `mastodon` `BrandIcon` glyph).

**2026-07-23 — Member-data accuracy fixes + campaign finance (Increment 4a)**
Paused feature work to fix member-data accuracy and add the first financial data. **Accuracy:** (1) "In office since" showed the *current* term's start (Jan 3 2025 for everyone re-elected into the 119th) — added `members.served_since` (0006), computed by walking back through contiguous same-chamber terms (Cantwell → 2001, Rogers → 2003; `term_start` kept, now meaning "current term began"). (2) Sponsored-bill counts reflected only the 250-bill enriched slice — added a per-member pipeline (`congress_member_sponsored`) hitting `/member/{bioguide}/sponsored-legislation` for the current Congress and upserting bill "index" rows (identity + title + latest action, sponsor = the member) **without** touching the enriched actions/cosponsors; the member endpoint now returns the true `sponsored_bills_total`. (3) Moved the Source-IDs strip to the bottom of the member page. **Finance (Increment 4a):** `member_finance` table (0007; per member per cycle) + `fec_finance` pipeline pulling OpenFEC `/candidate/{id}/totals` for each member's current-office FEC candidate id (chosen by `S`/`H` prefix) — receipts / disbursements / cash-on-hand / debts + the individual-vs-PAC-vs-party receipts split; key sent as the `X-Api-Key` header, never a URL param. New `FinanceCard` renders topline tiles + a proportional receipts-source bar on the member page. Requires `FEC_API_KEY` (free DATA.gov key) — **fail-soft/skipped without it**, exactly like the bills pipeline. Both new pipelines read the legislators staging file (DB-free) and register in `refresh_all` (+ daily scheduler jobs). **Budget note:** each deploy's `refresh_all` now adds ~537 Congress.gov + ~537 OpenFEC calls; both back off on 429. **Next:** named top donors + industries (OpenSecrets / Schedule A itemization), and widen bill/vote coverage.

**2026-07-23 — Congress dashboard + self-contained seat map + ZIP→reps lookup; front-page polish**
Turned the platform entry into a visual view of Congress. **Backend (all additive):** `zip_districts` table (0005; composite PK `(zip, state, district)`) + `zip_crosswalk.py` pipeline (public **Census ZCTA↔CD relationship file** — no auth, fetch-at-refresh like every other source; resolves the ZCTA/CD columns *by name prefix* and tries `cd119`→`cd118` so a redistricting-year publish gap can't break the pull; drops water-only slivers) + `normalize/zip_districts.py` (full delete+reload, chunked under the 32767-param cap), registered in `refresh.py` + a monthly scheduler job. New `routers/congress.py`: `/api/map` (party/link index keyed `STATE-DISTRICT` for the House, by state for the Senate — derived **entirely from `members`, zero new data dependency**), `/api/summary` (per-chamber D/R/I balance), `/api/lookup?zip=` (5-digit-validated → your senators by state + representative(s) by state+district; a boundary-straddling ZIP returns every match). **Frontend:** `/congress` (`force-dynamic`) is now the platform entry — `siteConfig.appUrl`, both "Enter GovMap" CTAs, and a new "Congress" nav item point here. `CongressCartogram` is a **self-contained computed hemicycle**: every seat is one member, party-colored from `/api/map`, hover-to-identify, click→profile, House/Senate toggle — no map tiles, no geometry files, no third-party requests (chosen over a geographic polygon map because district geometry can't be produced on the static build box — the geographic upgrade is deferred, see open items). `ZipLookup` + `CongressExplorer` tie the ZIP box to the chart (your reps get ringed); `ChamberSplit` shows the two chambers with party-balance bars; `/members` gains `[All|House|Senate]` tabs (`?chamber=`). **Front-page polish:** hero → "See your **government** clearly." (white-on-blue highlight box + red *clearly.*); the "Enter GovMap"/"How it works" CTAs are solid-but-glassy; the header bar is full-width (logo pinned far-left, nav far-right).

**2026-07-23 — UX visual polish (Gemini) + Claude finalize pass**
First real run of the Claude-builds / Gemini-polishes loop ([[gemini-division-of-labor]]): Gemini restyled the detail pages, `DetailKit`, roster, and search into a cohesive light "civic dashboard" (member profile header + stat strip, a proportional yea/nay tally bar and by-position grouping on votes, a vertical action timeline on bills, chair/ranking-hoisted committee rosters, member cards with avatars, a polished dark search dropdown) — no new dependencies, server/client boundaries intact. Claude's finalize pass then reconciled where Gemini's design outran the API contract: added `photo_url` to the bill-sponsor and committee-member query+response (so their avatars have a source) and to the matching `lib/api` types; added a `CommitteeMember` type alias; corrected the votes `totals` annotation to `Record<string, number | null>`; fixed the search empty-state check (it was counting the `query` string) and an invisible party dot; dropped unused imports. Lesson for future Gemini hand-offs: it will reach for fields/types that "should" exist — the finalize pass owns reconciling the data contract.

**2026-07-23 — Platform UX baseline: detail pages + universal search**
Turned the Legislative data into a navigable platform (the "SIEM for government" surface). **Backend:** `/api/search` — one grouped typeahead endpoint over members/bills/votes/committees (bound-parameter ILIKE with escaped LIKE metacharacters, length-bounded query, hard per-group caps; structured to add entity types). **Frontend baseline (Claude builds wiring + a plain-but-consistent baseline; Gemini does the visual polish — see [[gemini-division-of-labor]]):** `lib/api.ts` (typed responses + `serverApiBase()` vs build-time `publicApiBase`, `apiGet` that maps 404→notFound), `components/DetailKit.tsx` (shared server-safe primitives — `Section`/`Stat`/`PositionPill`/`CodePill`/`BackLink` + party/date helpers — the single restyle target), and four SSR detail pages: `/members/[bioguide]` (bio, cross-source IDs, committees, sponsored bills, voting record), `/bills/[billId]` (sponsor, action timeline, cosponsors), `/votes/[voteId]` (tallies + every member's position), `/committees/[committeeId]` (majority/minority roster). Every entity cross-links by bioguide, so a search result → member → their votes → a vote → other members all navigate. `components/UniversalSearch.tsx` is a debounced/abortable client typeahead wired into `SiteHeader` (centered on desktop app pages, in the mobile menu to keep the fixed-header height constant so `pt-24` still clears it); the roster rows now link to detail. All detail pages are `force-dynamic` (backend unreachable at image build). Deferred/next: visual polish (Gemini), a ZIP→district Mapbox map, bill/vote list pages, keyboard nav in search.

**2026-07-23 — Votes (Increment 3b — House Clerk + Senate LIS)**
Roll-call votes from the two authoritative XML sources, and the **id_crosswalk's first real cross-source payoff**. **Schema (0004):** `votes` (keyed `{h|s}{congress}-{session}-{roll}`, chamber/date/question/result/bill_id/totals JSONB/source_url) + `vote_positions` ((vote_id, bioguide_id), position). bioguide indexed, not FK (same current-only reasoning as bills). **Pipelines (a third source shape — parsed XML, so no Pydantic `*Raw`; manual `xml.etree` parse that skips bad rows, fails if none):** `house_clerk_votes.py` (clerk.house.gov/evs/{year}/roll{NNN}.xml — binary-searches the current max roll, pulls the most-recent VOTES_LIMIT newest-first; **House `name-id` IS the Bioguide ID** → positions join members directly) and `senate_lis_votes.py` (LIS menu → newest N individual vote files; **Senate keys members by `lis_member_id`, NOT bioguide**). **Both set a descriptive `User-Agent`** — the Clerk 403s the default requests UA. **Normalizer** `votes.py` loads a `id_crosswalk.lis → bioguide` map and resolves every Senate position through it (unresolved positions skipped + counted); House positions bind bioguide directly. Chunked inserts under the 32767-param cap (100 House votes × ~435 members ≈ 43k position rows). **Orchestration:** one `refresh_votes` runs both chamber pulls independently (one down → 'partial', both down → raise), then the shared normalizer; 30-min scheduler interval. **API:** `/api/votes` (filter chamber/congress/session/bill_id) + `/api/votes/{vote_id}` (every position, names left-joined); `/api/members/{bioguide}` gains `voting_record`. Config: `CONGRESS_SESSION` (2 = 2026), `VOTES_LIMIT`. Legislative core (members, committees, bills, votes) now flows end-to-end for the 119th.

**2026-07-22 — Bills (Increment 3a — Congress.gov)**
First data from the Congress.gov v3 API: current-Congress bills with sponsor, action timeline, and cosponsors. **Schema (0003):** `bills` (keyed `{type}{number}-{congress}`, e.g. `hr1-119`), `bill_actions` (per-bill timeline, full-replaced each refresh), `cosponsors`. Sponsor/cosponsor bioguide columns are **indexed but not FKs** — a bill's actors can include members no longer in the current-only `members` table; bioguide stays the logical join key without enforcing RI across that boundary. `status` is intentionally minimal (only the source-derived "Became Law"); the full truth lives in `bill_actions` (data-only, no invented status taxonomy). `summary_plain_english` exists but stays null (LLM work on hold). **Pipeline** (`congress_gov_bills.py`): bounded + incremental — pulls the most-recently-updated bills (`sort=updateDate desc`) up to `CONGRESS_GOV_BILL_LIMIT` (default 250), each enriched with detail + actions + cosponsors, so scheduled runs keep the "what's moving" set fresh and raising the cap widens coverage. The API key is sent as the **`X-Api-Key` header, never a URL param**, so it can't leak into exceptions/logs/`pipeline_status.detail`. **Normalizer** re-validates staged JSON through the `*Raw` schemas (so dates deserialize to `date` objects) and chunks inserts under Postgres' 32767-param cap. **API:** `/api/bills` (filter by congress/type/sponsor/policy_area) + `/api/bills/{bill_id}` (sponsor + actions + cosponsors, names left-joined from members); `/api/members/{bioguide}` gains `sponsored_bills`. Registered in `refresh.py` + scheduler (30-min interval). Config: `CONGRESS_NUMBER` (119, bump in 2027), `CONGRESS_GOV_BILL_LIMIT`. **Next: 3b — votes** (House Clerk XML + Senate LIS XML → `votes`, `vote_positions`; Senate votes arrive keyed by LIS ID, resolved to bioguide via `id_crosswalk` — the crosswalk's first real payoff).

**2026-07-22 — Legislative foundation (Increments 0-2 of the branch build)**
Started the Legislative-branch build-out (current 119th Congress; see the approved plan). **Schema (0002):** extends `members` (birthday/gender/contact/social/in_office/leadership_role) and adds `id_crosswalk` (the Bioguide → FEC/OpenSecrets/govtrack/… join backbone), `committees` + `committee_memberships`, and promotes `pipeline_status` from a JSON file to a table. Models live in `app/models/` and are all imported in `migrations/env.py`. Migration is hand-written (mirrors `0001`) since the build box has no Alembic; it applies on the server via `alembic upgrade head` at container start. **Observability (Inc 1):** `app/pipelines/status.py::record_run()` persists per-source status (+ optional `ALERT_WEBHOOK_URL`); `app/pipelines/refresh.py` is the single pull→normalize→status orchestration that both the scheduler and `scripts/deploy.sh` call (`python -m app.pipelines.refresh`); `app/scheduler.py` is now a job registry; `/internal/pipeline-status` reads the table. **Data (Inc 2):** the `congress_legislators` pipeline now stages three files (legislators + committees-current + committee-membership-current) and normalizers populate members (enriched), `id_crosswalk`, `committees`, and `committee_memberships`. **API:** `/api/committees` (+ `/{id}` detail with members) and `/api/members/{bioguide}` (detail with cross-source IDs + committee seats). Later increments: bills/votes (0003), finance/lobbying/disclosures (0004), member detail page (Inc 5).

### The golden pipeline pattern (clone this for every new source)

`congress_legislators` is the reference. A source is three layers, one file each:
1. **Pipeline** (`app/pipelines/<source>.py`): pull → validate with a Pydantic `*Raw` schema (skip individually bad rows, raise if none survive) → write staging JSON. DB-free (network + filesystem only). Runnable via `python -m ...`.
2. **Normalizer** (`app/normalize/<entity>.py`): read staging → map to canonical rows (apply the Bioguide/ID-crosswalk + ISO-8601 rules) → `pg_insert(...).on_conflict_do_update(...)` upsert.
3. **Orchestration + API**: register a `refresh_<source>()` in `app/pipelines/refresh.py` (`REFRESHERS`) and a cadence in `app/scheduler.py` (`JOBS`); add a router in `app/routers/`. `refresh_<source>()` records status via `record_run()`.

Two reference implementations exist to clone from:
- **Bulk-file source** → `congress_legislators` (one download, validate a list, stage). Best when the source publishes a full dataset.
- **Keyed REST API** → `congress_gov_bills` (paginate a list endpoint, then per-key fetch detail + sub-resources; bounded + incremental via an update-date sort; auth key in a **header**, never the URL; chunked inserts under Postgres' 32767-param cap; re-validate staged JSON in the normalizer so dates round-trip). Best for api.congress.gov / api.data.gov / FEC-style APIs.

**2026-07-22 — Design system + landing/app polish pass**
Comprehensive front-end design pass establishing a shared system the whole app inherits. Typography via `next/font` (Space Grotesk display + Inter body → CSS vars, wired into Tailwind `fontFamily`). New shared components: `SiteHeader` (fixed, glass-on-scroll, mobile hamburger; `marketing`/`app` variants), `SiteFooter` (Capitol backdrop, Explore/Project/Legal columns, social icons), `Reveal` (IntersectionObserver scroll-fade, reduced-motion-safe), `LegalLayout`. Landing hero gets a staggered on-load fade-up (pure CSS) and stronger scrim; About/Support fade in on scroll. Draft `/privacy` and `/security` pages. Root body is now navy so mobile overscroll blends into the dark hero/footer (iOS paints only the root bg-color in the rubber-band, so color-matching is the reliable fix). Added OpenGraph/Twitter card metadata (Capitol image) for rich social shares. Social links are placeholder `@govmapus` (X/Bluesky/Instagram) pending real accounts. Tokens: `govnavy-800`, `fade-up`/`fade-in` keyframes, `shadow-card`. No new runtime dependencies (motion is CSS + a tiny observer; icons stay inlined). **Note:** `next/font/google` fetches fonts at build time — the Docker build needs network (it already has it for npm).

Follow-up tweaks: header gained a **Sign in** link → `/account` placeholder ("accounts coming soon" — real auth/benefits TBD by the user); hero heading recolored for legibility over the bright image ("See your" white, "government." govred, "Clearly." bright blue `#5cb3ff`) with text-shadows, subtext brightened to white; hero copy updated ("end-to-end live-synced view", "No press. No spin.").

**2026-07-22 — Landing page: Capitol hero, transparent logo, support links**
Redesigned the marketing hero with a US Capitol sunset photo (`public/capitol-hero.jpg`) behind a navy gradient for legibility. Fixed the "off-color box" logo: the logo PNG's baked background is `#0A0E1E` but the page navy is `#070B1A`, so it read as a rectangle — generated `logo-dark-transparent.png` (alpha-keyed the dark background out, verified clean) and use it as the home-button logo everywhere on dark surfaces; the opaque `logo-dark.png`/`logo-light.png` are kept as the primary brand assets. Added a Support section with six active donation platforms (Patreon, Ko-fi, Buy Me a Coffee, Liberapay, Open Collective, thanks.dev) rendered with Simple Icons brand glyphs (`components/BrandIcon.tsx`, inlined — no icon dependency), plus a **"seeking a fiscal sponsor"** callout. `site-config` gained `supportLinks[]`; the unused `supportUrl` was removed.

**2026-07-22 — Redeploy hardening + full stack live in production**
Site live end-to-end at govmap.us through the dashboard-managed tunnel (marketing, `/members` with real portraits + party colors, 537 members). Made redeploy fully reproducible: root `.env.example` documents the two required secrets (`POSTGRES_PASSWORD`, `CLOUDFLARE_TUNNEL_TOKEN`); `deploy.sh` now writes a self-documenting `.env` on a fresh box and flags the missing tunnel token; README gained a "Rebuilding on a fresh box" runbook. The dashboard-managed tunnel's routes live in Cloudflare and survive a rebuild; its token is in `.env`. **Correction:** `.env` is not the only per-box state: PostgreSQL and persistent logs require separate recovery, and starting the deploy script is not a substitute for a verified restore. Tunnel ID `ebdeb681-961d-4321-8beb-2f14b35c6143`.

**2026-07-22 — Cloudflare Tunnel as a stack service**
Moved the tunnel from a per-box systemd unit (fragile: interactive `tunnel login`, on-disk credentials that can't live in the repo, and the source of a rebuild's Error 1033) into the compose stack. New `cloudflared` service runs a **dashboard-managed** tunnel via a token from `.env` (`CLOUDFLARE_TUNNEL_TOKEN`), under a `tunnel` compose profile that `scripts/deploy.sh` enables automatically when the token is present. Restoring that token reconnects the tunnel only; it does not recover the database or logs. Ingress (public hostnames → `http://frontend:3000` / `http://backend:8000`) is configured once in the Cloudflare Zero Trust dashboard; cloudflared shares the compose network so those service names resolve. The old CLI/systemd tunnel should be uninstalled (`sudo cloudflared service uninstall`) and its dashboard tunnel deleted.

**2026-07-21 — Single-source deploy script**
Added `scripts/deploy.sh` as the one deploy path: `git reset --hard origin/main` → ensure `.env` (generates `POSTGRES_PASSWORD` if missing) → `docker compose up -d --build` → poll `/health` (backend migrates on start) → refresh data (pipeline + normalize, non-fatal so a source outage can't fail the deploy) → prune → verify `photo_url` is populated. Idempotent, re-runnable, never touches `.env` or the Postgres volume. Takes `--no-data` for code-only changes. The GitHub Actions runner now just calls `bash /opt/govmap/scripts/deploy.sh`, so manual and automated deploys are literally the same script — no more copy-pasted command sequences, and a reliable manual deploy exists whenever the runner is down.

**2026-07-21 — Member photos + roster polish + branding**
Swapped `logo-dark.png`/`logo-light.png` for tight cropped lockups (the originals had large baked-in margins that made the wordmark render tiny) and resized every logo `<Image>` to the new ~3.13:1 aspect. Added **member portraits**: `normalize/members.py` now sets `photo_url` to the deterministic unitedstates/images URL (`https://unitedstates.github.io/images/congress/225x275/{bioguide}.jpg`, verified 200 image/jpeg) — no separate pull pipeline since the URL is fully derivable from the Bioguide ID. The roster renders them via a small `MemberAvatar` client component that falls back to initials on 404/missing, plus party-colored labels (govred/govblue). Added a targeted `.gitattributes` (LF for `*.sh`/`*.yml`/`Dockerfile`, binary for images) to end the CRLF churn and guarantee the deploy script stays LF on the Linux host.

Note: `photo_url` was previously left null by the normalizer (it was reserved for a separate images pipeline). Setting it deterministically means an existing DB needs one normalize run to backfill — future weekly scheduler runs handle it automatically.

**2026-07-21 — Closed the operational loop**
With the pipeline proven live, automated the parts that were manual. (1) **Auto-deploy**: `.github/workflows/deploy.yml` now runs on push to `main` via a self-hosted GitHub Actions runner on the VM — it `git reset --hard`s `/opt/govmap` to `origin/main` and `docker compose up -d --build`s (backend re-applies Alembic migrations on start). No SSH, no exposed ports. Runner install is a one-time server-side step (needs a GitHub registration token). (2) **Scheduler**: `backend/app/scheduler.py` (APScheduler, wired into the FastAPI lifespan) refreshes members weekly (Sun 07:00 UTC) so data no longer depends on a manual run. (3) **Secured `/internal/*`**: HTTP Basic Auth via `INTERNAL_USER`/`INTERNAL_PASSWORD`, locked by default when unset — it was reachable at `api.govmap.us/internal/*` with no auth. (4) **Fixed the roster cap**: the members query was hardcoded to `limit=535`, silently hiding the ~2 non-voting delegates the pipeline loads (537 total); raised to 600 on both API and frontend. This entry originally assumed a nightly `pg_dump` cron; the operator later reported that no backups are in place, so that cron cannot be assumed.

**2026-07-21 — Flattened frontend routing (fixed blank-page bug)**
The first deploy rendered blank: every page served HTML with no `<!DOCTYPE html>`/`<html>`/`<body>` (Quirks Mode + React #418/#423 hydration failure → React tore the tree down). Ruled out Cloudflare (Bot Fight Mode / JS Detections injection was a real but secondary red herring) and the middleware (removing it didn't help). Root cause: **the platform routes lived under `app/app/` — a route segment literally named `app` inside the App Router's own `app/` directory — which corrupted route resolution so Next.js used `app/app/layout.tsx` (a bare `<div>`, no `<html>`) as the root and skipped the real `app/layout.tsx` entirely.**

Fix: collapsed to a standard flat structure — marketing at `app/page.tsx` (`/`), members at `app/members/page.tsx` (`/members`), no nested `app/app/`, no middleware. **Deferred: the govmap.us / app.govmap.us subdomain split.** It required host-based rewriting (middleware or `app/app/` nesting) and was the source of this whole class of pain; re-introduce it only once the flat app is proven stable, using a tested approach (config-level `rewrites` or separate concerns). `cloudflared` still routes `app.govmap.us` → `localhost:3000`, which now just serves the same content as `govmap.us` — harmless; drop that ingress line when convenient. `middleware.ts` and `site-config`'s subdomain URLs were removed.

**2026-07-21 — Containerized deploy layer**
Added `backend/Dockerfile` (migrations-on-start + uvicorn, non-root) and a multi-stage `frontend/Dockerfile` (Next.js `standalone` output, non-root runner). Extended `docker-compose.yml` from Postgres-only to the full stack: `postgres` + `backend` (`127.0.0.1:8000`) + `frontend` (`127.0.0.1:3000`), all loopback-bound so `cloudflared` reaches them over localhost and nothing is publicly exposed. Server-side rendering in the frontend now reaches the backend over the internal compose network (`API_INTERNAL_URL=http://backend:8000`); `NEXT_PUBLIC_*` prod URLs are baked at build time via compose build args. First real production deploy target: the home Ubuntu VM behind the `govmap` cloudflared tunnel (govmap.us / app.govmap.us / api.govmap.us).

**2026-07-20 — Brand assets + marketing/platform split**
Received the first brand assets: `logo-dark.png` / `logo-light.png` (full lockups, opaque backgrounds baked in — not transparent, so they're placed as full-bleed treatments, not floated over arbitrary backgrounds). Sampled exact colors from the artwork rather than eyeballing hex values: navy `#070B1A`, red `#DD1922`, blue `#58A9E6`, now in `frontend/tailwind.config.ts` as `govnavy`/`govred`/`govblue`. Cropped a square Capitol-only mark from the dark logo (no source icon-only asset existed) for `frontend/app/icon.png`.

Split the frontend into two zones on one Next.js deployment: **govmap.us** (marketing site, `app/page.tsx`) and **app.govmap.us** (the platform, moved to `app/app/`), routed by hostname in `frontend/middleware.ts`. Cross-zone links (marketing's "Enter GovMap" button, the platform header's link back) go through `frontend/lib/site-config.ts` since they need to be absolute URLs, not relative paths, once the two zones are on different hosts in production. Social handles and a support/donation link are left empty in that config — nothing fake ships in the footer.

**2026-07-20 — Repo scaffold + pilot pipeline started**
Consolidated the original planning notes (six documents, written across earlier drafts with some mutual inconsistencies — see *Reconciliation notes* below) into this file, `README.md`, and `AGENTS.md`. Decided to prove the full pipeline contract (pull → validate → normalize → store → serve → display) on a single source — `congress-legislators` — end-to-end through a minimal FastAPI + Next.js stack, before parallelizing to the remaining 24 sources. LLM summarization and Redis caching are explicitly deferred (see `AGENTS.md` → Current explicit boundaries).

## Reconciliation notes

The original planning docs disagreed with each other in a few places. Resolved as follows:

- **Source count**: 25 sources (confirmed against the masterlist's own "25 total" tally).
- **JSON output count**: 24 canonical outputs — 23 domain outputs plus `pipeline_status.json` as the operational/health output. (One earlier doc's table listed only 23 total because it predated the addition of the Senate LDA and Financial Disclosures sources; another doc's checklist heading said "23 JSON output" but its own criteria table lists 24 — that was a leftover from before those two sources were added, not a real disagreement.)
- **Senate LDA source**: the original note that `lda.senate.gov` "shuts down June 30 2026" is confirmed and the site now redirects to **lda.gov**, with API docs at `lda.senate.gov/api/`. Build the `senate_lda.py` pipeline against the current `lda.gov` endpoint, not the legacy domain. API access is already in hand.
- **Repo folder structure doc**: discarded. It was carried over from an unrelated project (financial dashboard) and doesn't fit GovMap's domain. The structure actually in use is documented below under *Repository layout*.
- **Frontend framework**: Next.js (App Router), not the earlier draft's Vite + React Router.
- **Hosting**: self-hosted home VM behind `cloudflared` (no exposed ports), Tailscale-only SSH, GitHub Actions deploy — not the earlier draft's Hetzner VPS + PaaS. This is a deliberate cheap-and-temporary choice; see README's Tech stack section.
- **OpenSecrets bulk data license** ("free, non-commercial") confirmed compatible with GovMap's nonprofit, non-advertising model.

## Canonical source list (26)

Historical planning inventory: it is not a statement of current completeness
or confirmed source rights. The [platform roadmap](docs/platform-roadmap.md)
defines the proposed replacement coverage catalog and onboarding gates.

Status: `pilot` = actively being built against right now, `planned` = designed for, not yet started, `on hold` = deferred by product decision (not blocked technically).

| # | Source | Branch/category | Status |
| --- | --- | --- | --- |
| 1 | Congress.gov API | Legislative | **pilot** (bills, enrichment, committee meetings, civilian nominations) |
| 2 | unitedstates/congress-legislators | Legislative | **pilot** |
| 3 | unitedstates/congress (scrapers) | Legislative | planned |
| 4 | unitedstates/images | Legislative | planned |
| 5 | FEC API (OpenFEC) | Legislative/Executive | **pilot** (candidate finance totals, candidate catalog, election dates; receipts/independent spending blocked on rate limit) |
| 6 | OpenSecrets bulk data | Legislative | planned |
| 7 | Federal Register API | Executive | **pilot** (presidential documents, rules, proposed rules) |
| 8 | SAM.gov Federal Hierarchy API | Executive | planned |
| 9 | OPM PLUM website | Executive | planned |
| 10 | USASpending.gov API | Executive | **pilot** (top-tier agencies and budgets) |
| 11 | CourtListener API | Judicial | planned |
| 12 | Free Law Project judge photos | Judicial | planned |
| 13 | Census Data API | Geographic | planned |
| 14 | Open States API | State legislative | planned |
| 15 | Census TIGER/Line shapefiles | Geographic | planned |
| 16 | Census Geocoder API | Geographic | planned |
| 17 | Census of Governments | State/local | planned |
| 18 | Legistar | Local legislative | planned |
| 19 | Municode | Local legislative | planned |
| 20 | openstates/people | State executive | planned |
| 21 | Supreme Court Database (WashU) | Judicial | planned |
| 22 | PACER | Judicial | planned |
| 23 | NCSC Court Statistics Project | State judicial | planned |
| 24 | Senate LDA Lobbying API (lda.gov) | Federal legislative | planned — API access confirmed in hand |
| 25 | Congressional Financial Disclosures | Legislative/Judicial | planned |
| 26 | Census ZCTA↔CD relationship file | Geographic | **pilot** (ZIP→district lookup) |

## Canonical JSON outputs (24)

`members.json`, `votes.json`, `bills.json`, `campaign_finance.json`, `executive_officials.json`, `executive_actions.json`, `agencies.json`, `judges.json`, `opinions.json`, `spending.json`, `districts.json`, `scotus_cases.json`, `federal_cases.json`, `state_legislators.json`, `state_bills.json`, `state_executives.json`, `state_court_stats.json`, `state_districts.json`, `demographics.json`, `government_finances.json`, `local_legislation.json`, `local_officials.json`, `lobbying.json`, `financial_disclosures.json`, plus `pipeline_status.json`.

Field-level schemas per output carry over from the original planning docs unchanged; they're not reproduced here to avoid a second copy drifting out of sync — add them to the relevant Pydantic schema module as each output is actually built, since that's the version that has to be correct.

Note: `bills.json`, `executive_actions.json`, `opinions.json`, and `state_bills.json` originally specced a `summary_plain_english` field. That field is not being populated right now — see `AGENTS.md` → Current explicit boundaries. The schemas keep the field as nullable so it can be filled in later without a breaking migration.

## Repository layout

```
govmap.us/
├── backend/            # FastAPI app: pipelines, normalization, API
│   ├── Dockerfile      # migrations-on-start + uvicorn, non-root
│   ├── app/
│   │   ├── pipelines/  # one script per source, Layer 1
│   │   ├── normalize/  # one module per entity, Layer 2
│   │   ├── routers/    # API endpoints, Layer 3
│   │   ├── models/     # SQLAlchemy ORM models
│   │   ├── schemas/    # Pydantic validation/response models
│   │   ├── db.py
│   │   ├── config.py
│   │   └── main.py
│   ├── migrations/     # Alembic
│   └── data/staging/   # raw pipeline output, gitignored
├── frontend/           # Next.js app, one host, relative routes
│   ├── Dockerfile      # multi-stage, Next standalone output, non-root
│   ├── lib/            # API types, site-config, section registry, theme,
│   │                   # map workspace state, pure .mjs helpers (unit-tested)
│   ├── components/     # shared UI; dashboard/ holds panels, data states, charts
│   ├── tests/          # node --test suites for the lib/ helpers
│   ├── public/         # logo-dark.png, logo-light.png, capitol-hero.jpg
│   └── app/
│       ├── page.tsx    # Federal overview (/)
│       ├── map/        # the Congress map (/map)
│       ├── members/ bills/ votes/ committees/   # record lists and detail pages
│       ├── about/ security/ privacy/ support/   # project pages
│       └── icon.png    # favicon (cropped Capitol mark)
├── docker-compose.yml  # full stack: postgres + backend + frontend, loopback-bound
└── .github/workflows/  # CI (lint now, deploy once the runner exists)
```

## Phase checklist

Historical checklist; use the [platform roadmap](docs/platform-roadmap.md) for
the proposed next execution waves and the build log for verified completion.

Adapted from the original end-to-end plan, reordered to prove the pipeline contract on one source before fanning out — see the 2026-07-20 build log entry for why.

- [x] Repo scaffold, `.gitignore`, three canonical docs
- [ ] **Pilot**: `congress-legislators` pipeline → normalize → `members` table → `/api/members` → Next.js list page, running locally end-to-end
- [ ] Local dev loop verified (Postgres via `docker-compose`, backend, frontend all running together)
- [ ] CI: lint workflow green on push
- [ ] Fan out to remaining 24 source pipelines (Layer 1), reusing the pilot's pattern
- [ ] Normalization layer for all entities (Layer 2), `id_crosswalk` table populated
- [ ] All 24 JSON outputs live (Layer 3)
- [ ] FastAPI backend complete: all endpoints, Redis caching added *when needed*, APScheduler wiring
- [ ] Next.js frontend — Legislative branch complete
- [x] Next.js frontend — Executive & Judicial branches (Steps 4–5; agency leadership and non-Article III judges deferred, see the federal gap register)
- [ ] Full cross-branch bill pipeline view (waits on evidenced relationships, roadmap F5)
- [ ] Security hardening pass (rate limiting, CORS, dependency audit, load test)
- [ ] Self-hosted GitHub Actions runner + Tailscale deploy wired up
- [ ] Production launch on the home VM
- [ ] Post-launch: 30-day stability, then revisit LLM summarization with a real review process, then migrate to paid infrastructure once funded

## Known open items

- **PACER costs money per page**, not a flat quarterly fee — the pipeline needs to scope queries tightly and track spend, not just cap at "$30/qtr" and assume it holds.
- **OPM PLUM and White House scrapers are fragile by nature** (HTML scrapes with no API). They need to fail loudly on structural change, not silently return stale data — flagged in the original plan and still true.
- **Pipeline status is persisted in Postgres** (the `pipeline_status` table / `PipelineStatusRow`), written by `record_run()` and read by `/internal/pipeline-status`, so it survives restarts and redeploys. This supersedes the old ephemeral `pipeline_status.json` (promoted to a table in schema 0002) — no volume/permission concern remains. A fresh DB simply shows no rows until each source's first run.
- **2027 rollover: the tracked Congress/session/cycle are time-coupled and must be bumped together in January 2027.** All three are env-overridable (change the deploy `.env` + `docker-compose.yml` defaults, not code): `CONGRESS_NUMBER` 119 → 120, `CONGRESS_SESSION` 2 → 1 (120th's first session = 2027), and `FEC_CYCLE` 2026 → 2028. Defaults live in `backend/app/config.py`; the runtime values are wired in the backend and worker `environment:` blocks of `docker-compose.PaaS.yml` (backend only in the legacy `docker-compose.yml`). Roll all three at once — a mismatch (e.g. new Congress but old cycle) silently pulls the wrong session's bills/votes or the wrong finance cycle. `CONGRESS_NUMBER` also drives the bill page's "Ended" state (via `current_congress`): until it moves to 120, unfinished 119th-Congress bills keep reading "In progress". The per-run coverage caps (`CONGRESS_GOV_BILL_LIMIT`, `VOTES_LIMIT`) don't need touching; only these three values. The first members refresh of the new Congress will be withheld by the departure guard (more than 3 members leave); confirm it with `python -m app.pipelines.refresh members --allow-roster-turnover`.
- **Social handles and support links are live.** `frontend/lib/site-config.ts` lists the operator-confirmed `@govmapus` accounts, `support@govmap.us` and three donation platforms. Only real, owned accounts belong there.
- **Favicon is a stopgap crop**, not a designed icon mark — see README → *Sites & branding*. Fine for now, worth revisiting once there's a proper icon-only asset.
- **DNS not yet configured** for the `app.` subdomain split. `frontend/middleware.ts` assumes `app.govmap.us` resolves to the same deployment as `govmap.us` — that DNS record (and matching `cloudflared` routing) needs to exist before the split works in production.
- **The `/congress` map is a computed seat-chart, not geographic.** `CongressCartogram` draws one dot per member (a hemicycle) because congressional-district geometry can't be generated or downloaded on the static build box. The geographic upgrade — real district polygons — is deferred; when built it must stay self-contained (serve simplified geometry from our own API or a committed asset, **never** per-visitor third-party map tiles/tracking).
- **Campaign finance needs `FEC_API_KEY`.** `fec_finance.py` (OpenFEC candidate totals) is fail-soft: without a free DATA.gov key it records a non-fatal error and the member page shows no finance section. The key must be **both** in the VM `.env` **and** wired into the backend `environment:` block in `docker-compose.yml` (a value in `.env` alone is only used for `${...}` substitution — it isn't injected into the container automatically; same as `CONGRESS_GOV_API_KEY`). Topline totals + the Form 3 receipts breakdown (0009) and **named itemized donors** via on-demand Schedule A caching (0010, Increment 4b) are now built. **Donor _industries_** (CRP industry codes via OpenSecrets, own key/attribution — kept a separate taxonomy from NAICS per AGENTS.md) remain the next finance step.
- **Deploy runs CORE sources only.** `python -m app.pipelines.refresh` (the deploy step) refreshes just `members`, `bills`, `votes` — fast and well-behaved. The heavier / slow-cadence sources (`sponsored_bills`, `finance`, `zip_districts`, `committee_meetings`, `backfill_bills`) are in `EXTRA_REFRESHERS`, kept off the deploy hot path: they run on their own scheduler cadence (see `app/scheduler.py`) and on demand via `python -m app.pipelines.refresh <name>` (or `all`). A fresh environment fills itself: the worker runs every never-succeeded source at startup; `python -m app.pipelines.refresh bootstrap` does the complete one-time fill, nominations backlog included. (`donations` and bill enrichment-on-view have **no** refresher — they populate lazily at request time.)
- **FEC finance queries by candidate id (targeted, ~20 calls).** `fec_finance` calls `GET /candidates/totals` filtered to **our members' candidate ids in batches of 50** (repeatable `candidate_id` + `cycle` params, `sort=-cycle`, newest wins across the last `_CYCLE_SPAN` cycles). This covers all three Senate classes + the House in ~20 targeted calls — no scanning the ~3500-candidate field, and well under api.data.gov's ~1000 req/hr. Earlier designs (one call per member ~537; then an untargeted per-cycle bulk sweep ~100+) both burned the hourly budget. Idempotent (upsert on `(bioguide, cycle)`). **The budget still resets hourly** — if a run 429s because the hour is already spent (from prior runs), wait for the reset and run once.
- **Ruff is pinned via `backend/ruff.toml`.** CI runs an unpinned `pip install ruff`, whose default rule set shifts between releases; without a config, a new ruff version turned the lint red on unchanged code (B008 on every FastAPI `Depends`, UP on Alembic boilerplate, BLE/DTZ on intentional patterns). The config sets a deterministic `select = [E, F, UP, B]`, ignores `B008` (FastAPI idiom), and excludes `migrations/`.
- **ZIP crosswalk uses HUD (needs `HUD_API_TOKEN`).** Confirmed via directory listing that Census publishes **no** ZCTA↔CD relationship file (`rel2020/zcta520/` pairs ZCTA with county/place/tract/tabblock/cousub only). `zip_crosswalk.py` now uses the authoritative **HUD USPS ZIP→CD crosswalk** (huduser.gov, type 5), token as a Bearer header. Free token from huduser.gov; must also be in the backend `environment:` block (it is: `HUD_API_TOKEN`). Fail-soft without it — `/api/lookup` returns empty and the `/congress` ZIP box shows "couldn't match" until it's set + `refresh zip_districts` runs.
- **R0 deferred hardening (2026-11-11).** Each needs an operator decision or infrastructure fact first, not just code:
  - *Supply-chain pinning.* Done in R0 Phase A (2026-11-11): images are pinned by digest, Actions by SHA, and the backend installs and audits a hash-locked `requirements.txt`. What remains is upkeep: review and merge Dependabot's weekly PRs on `dev`, because pins that are never bumped become their own risk. Remove package-version floors once a base digest includes the fixes: backend libc6/libc-bin and zlib1g; frontend zlib1g and PAM; backup zlib and OpenSSL; database zlib, libxslt, krb5-libs, OpenSSL and libxml2.
  - *Trusted-proxy CIDRs.* `TRUSTED_PROXY_CIDRS` must name the PaaS's actual private subnet. A guessed range could trust a neighboring network's forged client IP headers; read the real subnet from the deployment before setting it.
  - *Committee-meeting history.* The meetings table is fully replaced with each chamber's 300 most-recently-updated meetings (`committee_meetings_limit`), so older meetings drop out. Keeping history needs an append/upsert model and a migration (roadmap history lane).
  - *Script/style CSP.* Only `frame-ancestors` is enforced. A full CSP needs per-request nonces (making pages dynamic) plus Cloudflare Turnstile allowances; roll it out report-only first.
  - *HUD page cap.* `zip_crosswalk` now fails rather than staging a partial set if HUD needs more than 60 pages. If that error appears, check the page-1 log's metadata and raise `_MAX_PAGES` deliberately.
  - *Python runtime CVEs below the gate.* Moving to Python 3.13.18 cleared 6 of the 9 medium/low CPython findings Grype reported on 3.11.18. CVE-2025-15367, CVE-2026-116566 and CVE-2026-103995 remain on 3.13.18 (no 3.13 fix version when checked); they close with a later 3.13 patch picked up by a Dependabot digest bump. Do not suppress them.
- **R1 Phase B leftovers.** Stale `member_terms` rows (a term the upstream file later drops or re-dates) are not deleted. Only current members' terms load; historical members need the `legislators-historical` file. Run history is readable through `/internal/source-runs`.
- **R2 worker split leftovers.**
  - *Shared budget ledger release.* Implemented above in migration 0015;
    CI and dev acceptance remain. It coordinates one database only; source
    credentials must remain distinct between dev and production.
  - *Staging is a latest-only snapshot.* The worker's staging volume keeps
    each source's most recent file, not a history; replaying older input
    needs the retained, versioned raw storage in roadmap R2.
  - *Threads outlive a cancel.* Synchronous pipeline steps run in threads that keep going after their refresh is cancelled. The process then exits when Docker kills it at the end of the grace period, and the run is still recorded as `abandoned` first.
