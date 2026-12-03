import Link from "next/link";
import { LocalList } from "@/components/LocalList";
import { Suspense, type ReactNode } from "react";

import { ChartFigure, type LegendItem } from "@/components/dashboard/ChartFigure";
import { DataState, LoadingBlock } from "@/components/dashboard/DataState";
import { Hemicycle } from "@/components/dashboard/Hemicycle";
import { Metric, Panel, PanelLink } from "@/components/dashboard/Panel";
import { WeeklyBars } from "@/components/dashboard/WeeklyBars";
import { CapitolBackdrop } from "@/components/PageBanner";
import {
  apiGet,
  type Overview,
  type OverviewActivity,
  type OverviewMeeting,
  type SourceFreshness,
} from "@/lib/api";
import { formatMoneyScaled } from "@/lib/executive.mjs";
import type { ExecutiveOverview } from "@/lib/executive-types";
import { formatDateUTC, formatMeetingTime } from "@/lib/format";
import type { JudicialOverview } from "@/lib/judicial-types";

// Rendered on demand — the backend isn't reachable during the image build.
export const dynamic = "force-dynamic";

export const metadata = {
  description:
    "A sourced, nonpartisan overview of the federal government: who holds each seat in Congress, how often each chamber votes, the bills and laws on file, and what's next on the committee calendar.",
};

const NUMBER = new Intl.NumberFormat("en-US");

const LEVELS = [
  { label: "Federal", href: "/", live: true },
  { label: "State", href: "/about#coverage", live: false },
  { label: "Local", href: "/about#coverage", live: false },
] as const;

const BRANCHES = [
  { id: "legislative", branch: "Legislative", name: "Congress", live: true },
  { id: "executive", branch: "Executive", name: "The White House & agencies", live: true },
  { id: "judicial", branch: "Judicial", name: "The federal courts", live: true },
] as const;

function ordinal(n: number): string {
  const lastTwo = n % 100;
  const last = n % 10;
  if (lastTwo >= 11 && lastTwo <= 13) return `${n}th`;
  return `${n}${last === 1 ? "st" : last === 2 ? "nd" : last === 3 ? "rd" : "th"}`;
}

/** Total of the weeks that were collected; null when none were. */
function sumCollected(values: (number | null)[]): number | null {
  const known = values.filter((v): v is number => v !== null);
  return known.length === 0 ? null : known.reduce((a, b) => a + b, 0);
}

function countOrMissing(value: number | null): string {
  return value === null ? "Not collected" : NUMBER.format(value);
}

function weekLabel(weeks: string[], i: number): string {
  return `${formatDateUTC(weeks[i])}${i === weeks.length - 1 ? " (so far)" : ""}`;
}

function weekRange(weeks: string[]): string {
  if (weeks.length === 0) return "";
  return `Weeks of ${formatDateUTC(weeks[0])} to ${formatDateUTC(weeks[weeks.length - 1])}`;
}

function sourceNamed(sources: SourceFreshness[], name: string): SourceFreshness | undefined {
  return sources.find((s) => s.name === name);
}

// --- Header ---------------------------------------------------------------

function StatusChip({ live }: { live: boolean }) {
  return live ? (
    <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-green-500/20 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-green-200">
      <span className="h-1.5 w-1.5 rounded-full bg-green-400" aria-hidden="true" />
      Live
    </span>
  ) : (
    <span className="shrink-0 rounded-full bg-white/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-white/70">
      Planned
    </span>
  );
}

function OverviewHeader() {
  return (
    <section className="chrome relative isolate overflow-hidden bg-govnavy-800 text-white">
      <CapitolBackdrop position="center" priority />
      <div className="mx-auto max-w-7xl px-4 pb-8 pt-28 sm:px-6 sm:pt-32">
        <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-5">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-wider text-white/60">
              From City Council to Congress
            </p>
            <h1 className="mt-2 font-display text-3xl font-bold tracking-tight sm:text-4xl">Federal overview</h1>
            <p className="mt-2 leading-relaxed text-white/80">
              The federal government at a glance, every figure taken from an official public source: Congress,
              the White House and the agencies, and the federal courts.
            </p>
          </div>
          <nav aria-label="Level of government">
            <ul className="inline-flex rounded-full border border-white/15 bg-white/10 p-1 backdrop-blur">
              {LEVELS.map((level) => (
                <li key={level.label}>
                  <Link
                    href={level.href}
                    aria-current={level.live ? "page" : undefined}
                    className={`inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-sm font-semibold transition-colors ${
                      level.live ? "bg-white text-govnavy shadow" : "text-white/75 hover:text-white"
                    }`}
                  >
                    {level.label}
                    {!level.live && (
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-white/50">
                        Planned
                      </span>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        </div>

        <nav aria-label="Branches of government" className="mt-6">
          <ul className="grid gap-3 sm:grid-cols-3">
            {BRANCHES.map((b) => (
              <li key={b.id}>
                <a
                  href={`#${b.id}`}
                  className="flex h-full items-start justify-between gap-3 rounded-xl border border-white/15 bg-white/5 px-4 py-3 backdrop-blur transition-colors hover:border-white/30 hover:bg-white/10"
                >
                  <span className="min-w-0">
                    <span className="block text-[11px] font-semibold uppercase tracking-wider text-white/60">
                      {b.branch}
                    </span>
                    <span className="block font-semibold">{b.name}</span>
                  </span>
                  <StatusChip live={b.live} />
                </a>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </section>
  );
}

// --- Legislative ----------------------------------------------------------

/** A chart slot with nothing to draw: its title plus the reason why. */
function ChartPlaceholder({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <h4 className="font-display text-sm font-bold text-ink">{title}</h4>
      <div className="mt-3">{children}</div>
    </div>
  );
}

function VotesChart({ activity, publisher }: { activity: OverviewActivity; publisher?: string }) {
  const { weeks, votes, votes_covered_from: from } = activity;
  const title = "Roll-call votes per week";
  const house = sumCollected(votes.house);
  const senate = sumCollected(votes.senate);

  if (house === null && senate === null) {
    return (
      <ChartPlaceholder title={title}>
        <DataState kind="missing">No roll calls are stored for these weeks yet, so there is nothing to count.</DataState>
      </ChartPlaceholder>
    );
  }

  const gaps = [...votes.house, ...votes.senate].some((v) => v === null);
  const legend: LegendItem[] = [
    { label: "House", swatch: "bg-series-house" },
    { label: "Senate", swatch: "bg-series-senate" },
    ...(gaps ? [{ label: "Not collected", dashed: true }] : []),
  ];
  const held = [
    house === null ? null : `${NUMBER.format(house)} in the House`,
    senate === null ? null : `${NUMBER.format(senate)} in the Senate`,
  ].filter((part): part is string => part !== null);
  const startsFrom = (chamber: string, iso: string | null) =>
    `${chamber} ${iso ? `from ${formatDateUTC(iso)}` : "not collected"}`;

  return (
    <ChartFigure
      title={title}
      period={`${weekRange(weeks)} · roll calls held`}
      summary={`${held.join(" and ")} over the last ${weeks.length} weeks, counting the current week so far.`}
      legend={legend}
      source={publisher ?? "Official House and Senate roll-call records"}
      coverage={`Stored roll calls run ${startsFrom("House", from.house)}; ${startsFrom("Senate", from.senate)}.${
        gaps ? " Weeks before a chamber’s first stored roll call show as not collected, not as zero." : ""
      }`}
      table={{
        head: ["Week of", "House", "Senate"],
        rows: weeks.map((_, i) => [
          weekLabel(weeks, i),
          countOrMissing(votes.house[i] ?? null),
          countOrMissing(votes.senate[i] ?? null),
        ]),
      }}
    >
      <WeeklyBars
        weeks={weeks}
        series={[
          { label: "House", values: votes.house, barClass: "bg-series-house" },
          { label: "Senate", values: votes.senate, barClass: "bg-series-senate" },
        ]}
      />
    </ChartFigure>
  );
}

function BillsChart({
  activity,
  congress,
  publisher,
}: {
  activity: OverviewActivity;
  congress: number;
  publisher?: string;
}) {
  const { weeks, bills_introduced: bills } = activity;
  const title = "Measures introduced per week";
  const total = bills.reduce((a, b) => a + b, 0);
  const caveat =
    "GovMap holds the measures sponsored by current members plus recently updated ones, so this is not the official count.";

  if (total === 0) {
    return (
      <ChartPlaceholder title={title}>
        <DataState kind="empty">
          None of the measures on file were introduced in these weeks. {caveat}
        </DataState>
      </ChartPlaceholder>
    );
  }

  return (
    <ChartFigure
      title={title}
      period={`${weekRange(weeks)} · bills and resolutions`}
      summary={`${NUMBER.format(total)} measures on file were introduced over the last ${weeks.length} weeks, counting the current week so far. ${caveat}`}
      legend={[{ label: "Measures introduced", swatch: "bg-series-bills" }]}
      source={publisher ?? "Congress.gov"}
      coverage={`${ordinal(congress)} Congress measures GovMap holds, by introduced date.`}
      table={{
        head: ["Week of", "Introduced"],
        rows: weeks.map((_, i) => [weekLabel(weeks, i), NUMBER.format(bills[i] ?? 0)]),
      }}
    >
      <WeeklyBars weeks={weeks} series={[{ label: "Introduced", values: bills, barClass: "bg-series-bills" }]} />
    </ChartFigure>
  );
}

function statusTone(status: string): string {
  return /cancel/i.test(status)
    ? "border-red-200 bg-red-50 text-red-800"
    : "border-amber-200 bg-amber-50 text-amber-900";
}

function MeetingsPanel({ meetings, source }: { meetings: OverviewMeeting[]; source?: SourceFreshness }) {
  return (
    <Panel eyebrow="On the calendar" title="Upcoming committee meetings">
      {meetings.length === 0 ? (
        source?.last_success ? (
          <DataState kind="empty">No upcoming committee meetings are on file.</DataState>
        ) : (
          <DataState kind="missing">Committee schedules haven’t loaded yet.</DataState>
        )
      ) : (
        <LocalList
          id="overview-meetings"
          label="Upcoming meetings"
          scope="Searches the overview's loaded meeting subset"
          groupLabel="chambers"
          as="ol"
          className="divide-y divide-line"
          items={meetings.map((m) => {
            const flagged = m.status && m.status !== "Scheduled" ? m.status : null;
            return {
              id: m.event_id,
              name: m.title ?? m.committee_name,
              date: m.starts_at,
              group: m.chamber,
              text: `${m.title ?? ""} ${m.committee_name} ${m.chamber ?? ""} ${m.meeting_type ?? ""} ${m.status ?? ""}`,
              content: (
              <li
                key={m.event_id}
                className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:gap-5"
              >
                <p className="shrink-0 text-xs font-semibold tabular-nums text-ink-soft sm:w-48 sm:pt-0.5">
                  <time dateTime={m.starts_at}>{formatMeetingTime(m.starts_at) ?? "Time not published"}</time>
                </p>
                <div className="min-w-0">
                  <Link
                    href={`/committees/${m.committee_id}`}
                    className="font-semibold text-ink transition-colors hover:text-govblue-600"
                  >
                    {m.committee_name}
                  </Link>
                  {m.title && <p className="mt-0.5 line-clamp-2 text-sm text-ink-soft">{m.title}</p>}
                  {(m.chamber || m.meeting_type || flagged) && (
                    <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-muted">
                      {[m.chamber, m.meeting_type].filter(Boolean).join(" · ")}
                      {flagged && (
                        <span className={`rounded-full border px-2 py-0.5 font-semibold ${statusTone(flagged)}`}>
                          {flagged}
                        </span>
                      )}
                    </p>
                  )}
                </div>
              </li>
              ),
            };
          })}
        />
      )}
      <p className="mt-4 text-xs text-ink-muted">
        Eastern time, status as published. Source: {source?.publisher ?? "Congress.gov"}.
      </p>
    </Panel>
  );
}

function Legislative({ data }: { data: Overview }) {
  const { chambers, activity, sources } = data;
  const house = sumCollected(activity.votes.house);
  const senate = sumCollected(activity.votes.senate);
  const rollCalls = house === null && senate === null ? null : (house ?? 0) + (senate ?? 0);
  const asOf = formatMeetingTime(data.generated_at);

  return (
    <section id="legislative" aria-labelledby="legislative-heading" className="min-w-0 scroll-mt-24 space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Legislative branch</p>
          <h2 id="legislative-heading" className="font-display text-2xl font-bold tracking-tight text-ink">
            Congress
          </h2>
          <p className="text-sm text-ink-soft">
            The {ordinal(data.congress)} Congress
            {asOf && (
              <>
                {" "}
                · as of <time dateTime={data.generated_at}>{asOf}</time>
              </>
            )}
            {" · "}
            <Link href="/status" className="font-semibold text-govblue-600 transition-colors hover:text-ink">
              Data status
            </Link>
          </p>
        </div>
        <PanelLink href="/map">Open the Congress map</PanelLink>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Metric
          label="Members in office"
          value={NUMBER.format(chambers.house.total + chambers.senate.total)}
          detail={`House ${NUMBER.format(chambers.house.total)} · Senate ${NUMBER.format(chambers.senate.total)}, House delegates included`}
          href="/members"
        />
        <Metric
          label="Laws enacted"
          value={NUMBER.format(data.laws_enacted)}
          detail={`Measures on file that became law in the ${ordinal(data.congress)} Congress`}
          href="/bills?status=became-law"
        />
        <Metric
          label="Measures on file"
          value={NUMBER.format(data.bills_in_congress)}
          detail="Bills and resolutions GovMap holds for this Congress, not the official total"
          href="/bills"
        />
        <Metric
          label={`Roll calls · ${activity.weeks.length} weeks`}
          value={rollCalls === null ? "—" : NUMBER.format(rollCalls)}
          detail={`House ${countOrMissing(house)} · Senate ${countOrMissing(senate)}`}
          href="/votes"
        />
      </div>

      <Panel eyebrow="Seats held now" title="Party balance">
        <div className="grid gap-8 sm:grid-cols-2">
          <Hemicycle name="House" balance={chambers.house} />
          <Hemicycle name="Senate" balance={chambers.senate} />
        </div>
        <p className="mt-4 text-xs leading-relaxed text-ink-muted">
          Members in office today, including the House’s non-voting delegates; vacant seats are not drawn.
          Independents and members of other parties are grouped together. Source:{" "}
          {sourceNamed(sources, "congress_legislators")?.publisher ?? "the congress-legislators project"}.
        </p>
      </Panel>

      <Panel eyebrow={`Last ${activity.weeks.length} weeks`} title="Weekly activity">
        <div className="grid gap-10 lg:grid-cols-2">
          <VotesChart activity={activity} publisher={sourceNamed(sources, "votes")?.publisher} />
          <BillsChart
            activity={activity}
            congress={data.congress}
            publisher={sourceNamed(sources, "congress_gov_bills")?.publisher}
          />
        </div>
      </Panel>

      <MeetingsPanel meetings={data.upcoming_meetings} source={sourceNamed(sources, "committee_meetings")} />
    </section>
  );
}

// --- Executive ------------------------------------------------------------

const countFacets = (facets: { count: number }[]) => facets.reduce((total, facet) => total + facet.count, 0);

function OverviewFact({ label, value, detail, href }: { label: string; value: string; detail: string; href: string }) {
  return (
    <li className="py-2.5 first:pt-0 last:pb-0">
      <Link href={href} className="group block">
        <span className="block text-[11px] font-semibold uppercase tracking-wider text-ink-muted">{label}</span>
        <span className="block font-display text-xl font-bold tabular-nums text-ink transition-colors group-hover:text-govblue-600">
          {value}
        </span>
        <span className="block text-xs text-ink-muted">{detail}</span>
      </Link>
    </li>
  );
}

function ExecutiveBranch({ overview }: { overview: ExecutiveOverview | null }) {
  const fiscalYear = overview?.reference_fiscal_year ?? null;
  return (
    <Panel id="executive" level={2} eyebrow="Executive branch" title="The White House & agencies" className="scroll-mt-24">
      {!overview ? (
        <DataState kind="error" title="Executive branch figures couldn’t load">
          Please refresh in a moment.
        </DataState>
      ) : (
        <ul className="divide-y divide-line">
          <OverviewFact
            label={fiscalYear ? `FY ${fiscalYear} budgetary resources` : "Agency budgetary resources"}
            value={formatMoneyScaled(overview.reference_budgetary_resources)}
            detail={`${NUMBER.format(countFacets(overview.agencies_by_branch))} agencies · USAspending.gov${
              fiscalYear && !overview.reference_fiscal_year_complete ? " · year in progress" : ""
            }`}
            href="/executive"
          />
          <OverviewFact
            label="Presidential documents & rules"
            value={NUMBER.format(countFacets(overview.documents_by_kind))}
            detail={overview.documents_since
              ? `Published since ${formatDateUTC(overview.documents_since)} · Federal Register`
              : "Not loaded yet · Federal Register"}
            href="/executive/documents"
          />
          <OverviewFact
            label={`Nominations · ${ordinal(overview.nominations_congress)} Congress`}
            value={NUMBER.format(countFacets(overview.nominations_by_status))}
            detail={`${NUMBER.format(
              overview.nominations_by_status.find((facet) => facet.value === "confirmed")?.count ?? 0,
            )} confirmed · Congress.gov${
              overview.nominations_backlog ? ` · ${NUMBER.format(overview.nominations_backlog)} still syncing` : ""
            }`}
            href="/executive/nominations"
          />
        </ul>
      )}
      <p className="mt-4 text-xs leading-relaxed text-ink-muted">
        Agency leadership is not shown: no official source publishes a machine-readable roster of agency heads.
      </p>
      <div className="mt-3">
        <PanelLink href="/executive">Open the Executive branch</PanelLink>
      </div>
    </Panel>
  );
}

// --- Judicial -------------------------------------------------------------

function JudicialBranch({ overview }: { overview: JudicialOverview | null }) {
  const sitting = overview?.sitting_by_status.reduce((total, facet) => total + facet.count, 0) ?? 0;
  const current = overview?.vacancy_reports.find((report) => report.kind === "current");
  return (
    <Panel id="judicial" level={2} eyebrow="Judicial branch" title="The federal courts" className="scroll-mt-24">
      {!overview ? (
        <DataState kind="error" title="Judicial branch figures couldn’t load">
          Please refresh in a moment.
        </DataState>
      ) : (
        <ul className="divide-y divide-line">
          <OverviewFact
            label="Sitting Article III judges"
            value={overview.judges_loaded ? NUMBER.format(sitting) : "Not loaded"}
            detail="Active and senior status · Federal Judicial Center"
            href="/judicial/judges"
          />
          <OverviewFact
            label="Current judicial vacancies"
            value={current ? NUMBER.format(current.published_total) : "Not loaded"}
            detail={current
              ? `As of ${formatDateUTC(current.as_of)}${current.stale ? " · out of date" : ""} · U.S. Courts`
              : "Not loaded yet · U.S. Courts"}
            href="/judicial/vacancies"
          />
          <OverviewFact
            label={overview.supreme_court_term === null
              ? "Supreme Court slip opinions"
              : `Supreme Court · October Term ${overview.supreme_court_term}`}
            value={NUMBER.format(overview.supreme_court_opinions)}
            detail="Slip opinions released · supremecourt.gov"
            href="/judicial/supreme-court"
          />
        </ul>
      )}
      <p className="mt-4 text-xs leading-relaxed text-ink-muted">
        Opinions link to the official record; GovMap publishes no legal summaries or predicted outcomes.
      </p>
      <div className="mt-3">
        <PanelLink href="/judicial">Open the Judicial branch</PanelLink>
      </div>
    </Panel>
  );
}

// --- Elections, money & accountability ------------------------------------

// Only the fields this panel reads; the full shapes live with each section page.
type ElectionCatalogSummary = {
  finance_cycle: number;
  available: boolean;
  candidate_count: number;
};

type MoneySummary = {
  finance_cycle: number;
  available: boolean;
  coverage: { candidate_count: number } | null;
};

type AccountabilitySummary = {
  loaded: boolean;
  published: number;
  published_people: number;
};

function ElectionsMoneyAccountability({
  elections,
  money,
  accountability,
}: {
  elections: ElectionCatalogSummary | null;
  money: MoneySummary | null;
  accountability: AccountabilitySummary | null;
}) {
  return (
    <Panel id="elections" level={2} eyebrow="Elections & accountability" title="Candidates, campaign money & records" className="scroll-mt-24">
      <ul className="divide-y divide-line">
        <OverviewFact
          label={elections ? `Federal candidates · ${elections.finance_cycle} cycle` : "Federal candidates"}
          value={elections?.available ? NUMBER.format(elections.candidate_count) : "Not loaded"}
          detail="Registered with the FEC · House, Senate & President"
          href="/elections"
        />
        <OverviewFact
          label={money ? `Campaign finance summaries · ${money.finance_cycle} cycle` : "Campaign finance summaries"}
          value={money?.available && money.coverage ? NUMBER.format(money.coverage.candidate_count) : "Not loaded"}
          detail="Candidate committee totals · FEC"
          href="/money"
        />
        <OverviewFact
          label="Published accountability records"
          value={accountability?.loaded ? NUMBER.format(accountability.published) : "Not loaded"}
          detail={accountability?.loaded
            ? `${NUMBER.format(accountability.published_people)} members of Congress · GovTrack`
            : "Members of Congress · GovTrack"}
          href="/accountability"
        />
      </ul>
      <p className="mt-4 text-xs leading-relaxed text-ink-muted">
        Each figure counts a different thing from a different source; they are not comparable with one another.
      </p>
    </Panel>
  );
}

// --- Page -----------------------------------------------------------------

async function failSoft<T>(path: string): Promise<T | null> {
  try {
    return await apiGet<T>(path);
  } catch (err) {
    console.error(err);
    return null;
  }
}

async function OverviewBody() {
  const [data, executive, judicial, elections, money, accountability] = await Promise.all([
    failSoft<Overview>("/api/overview"),
    failSoft<ExecutiveOverview>("/api/executive/overview"),
    failSoft<JudicialOverview>("/api/judicial/overview"),
    failSoft<ElectionCatalogSummary>("/api/elections/candidates?limit=1"),
    failSoft<MoneySummary>("/api/money/candidates?limit=1"),
    failSoft<AccountabilitySummary>("/api/accountability/coverage"),
  ]);

  if (!data) {
    return (
      <DataState kind="error" title="The federal overview couldn’t load">
        GovMap’s data service didn’t respond. Please refresh in a moment.
      </DataState>
    );
  }

  return (
    <div className="grid animate-subtle-fade-in gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <Legislative data={data} />
      <div className="grid content-start gap-6 md:grid-cols-2 xl:grid-cols-1">
        <ExecutiveBranch overview={executive} />
        <JudicialBranch overview={judicial} />
        <ElectionsMoneyAccountability elections={elections} money={money} accountability={accountability} />
      </div>
    </div>
  );
}

function OverviewSkeleton() {
  return (
    <div role="status" className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <span className="sr-only">Loading the federal overview…</span>
      <div className="space-y-6">
        <LoadingBlock className="h-16" />
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <LoadingBlock key={i} className="h-28" />
          ))}
        </div>
        <LoadingBlock className="h-72" />
        <LoadingBlock className="h-96" />
      </div>
      <div className="grid content-start gap-6 md:grid-cols-2 xl:grid-cols-1">
        <LoadingBlock className="h-64" />
        <LoadingBlock className="h-64" />
      </div>
    </div>
  );
}

export default function OverviewPage() {
  return (
    <main className="bg-canvas pb-20">
      <OverviewHeader />
      <div className="mx-auto max-w-7xl px-4 pt-8 sm:px-6">
        <Suspense fallback={<OverviewSkeleton />}>
          <OverviewBody />
        </Suspense>
      </div>
    </main>
  );
}
