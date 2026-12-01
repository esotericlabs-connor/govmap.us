import Link from "next/link";

import { AccountabilityCases, AccountabilitySourceNote } from "@/components/AccountabilityCases";
import { DataState } from "@/components/dashboard/DataState";
import { Metric, Panel } from "@/components/dashboard/Panel";
import { formatDate } from "@/components/DetailKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet, type AccountabilityCaseList, type AccountabilityCoverage, type AccountabilityFacet } from "@/lib/api";
import {
  accountabilityApiQuery,
  accountabilityPageHref,
  hasFilters,
  OUTCOME_LABELS,
  PAGE_SIZE,
  readAccountabilityQuery,
  STATUS_LABELS,
  TOPIC_LABELS,
} from "@/lib/accountability.mjs";

// Rendered on demand — the backend isn't reachable during the image build.
export const dynamic = "force-dynamic";
export const metadata = {
  title: "Accountability",
  description:
    "Sourced congressional misconduct records, investigations and their outcomes, linked to Bioguide IDs.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;
type Filters = ReturnType<typeof readAccountabilityQuery>["filters"];

const linkClass = "font-semibold text-govblue-600 underline-offset-2 hover:underline";
const controlClass = "h-10 min-w-0 rounded-lg border border-line bg-canvas px-3 text-base text-ink outline-none focus:border-govblue-600 focus:ring-2 focus:ring-govblue-600/20 sm:text-sm";

async function load(
  filters: Filters,
  offset: number,
): Promise<{ list: AccountabilityCaseList; coverage: AccountabilityCoverage } | null> {
  try {
    const [list, coverage] = await Promise.all([
      apiGet<AccountabilityCaseList>(`/api/accountability/cases?${accountabilityApiQuery(filters, offset)}`),
      apiGet<AccountabilityCoverage>("/api/accountability/coverage"),
    ]);
    return { list, coverage };
  } catch (err) {
    console.error(err);
    return null;
  }
}

function options(labels: Readonly<Record<string, string>>, facets: AccountabilityFacet[], all: string) {
  const counts = new Map(facets.map((facet) => [facet.value, facet.count]));
  return [
    { value: "", label: all },
    ...Object.entries(labels).map(([value, label]) => ({
      value,
      label: `${label} (${(counts.get(value) ?? 0).toLocaleString()})`,
    })),
  ];
}

function FilterForm({ filters, list }: { filters: Filters; list: AccountabilityCaseList | null }) {
  const facets = list?.facets ?? { topics: [], outcomes: [], statuses: [] };
  const selects = [
    { name: "topic", label: "Topic", value: filters.topic, options: options(TOPIC_LABELS, facets.topics, "All topics") },
    { name: "outcome", label: "Outcome", value: filters.outcome, options: options(OUTCOME_LABELS, facets.outcomes, "Any outcome") },
    { name: "status", label: "Case status", value: filters.status, options: options(STATUS_LABELS, facets.statuses, "Any status") },
  ];
  const years = [
    { name: "year_from", label: "First action from (year)", value: filters.year_from },
    { name: "year_to", label: "First action through (year)", value: filters.year_to },
  ];
  // A plain GET form: filtering works without client JavaScript.
  return (
    <form method="get" action="/accountability" role="search" aria-label="Filter accountability records" className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {selects.map((field) => (
          <label key={field.name} className="flex min-w-0 flex-col gap-1 text-xs font-semibold text-ink-soft">
            {field.label}
            <select name={field.name} defaultValue={field.value} className={controlClass}>
              {field.options.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </label>
        ))}
        {years.map((field) => (
          <label key={field.name} className="flex min-w-0 flex-col gap-1 text-xs font-semibold text-ink-soft">
            {field.label}
            <input name={field.name} type="number" min={1789} max={2100} step={1} defaultValue={field.value} className={controlClass} />
          </label>
        ))}
      </div>
      <div className="flex items-center gap-4">
        <button type="submit" className="h-10 rounded-lg bg-govnavy px-4 text-sm font-semibold text-white hover:bg-govblue-600">
          Apply filters
        </button>
        {hasFilters(filters) && <Link href="/accountability" className={linkClass}>Clear filters</Link>}
      </div>
    </form>
  );
}

function Coverage({ coverage }: { coverage: AccountabilityCoverage }) {
  const withheld = coverage.withheld_review + coverage.withheld_ambiguous
    + coverage.withheld_identity + coverage.withheld_manual;
  const rows: [string, number][] = [
    ["Awaiting revision review", coverage.withheld_review],
    ["Ambiguous case identity", coverage.withheld_ambiguous],
    ["Person not matched to a Bioguide ID", coverage.withheld_identity],
    ["Withheld after manual review", coverage.withheld_manual],
  ];
  return (
    <Panel level={2} title="Source and coverage" eyebrow="Transparency">
      <div className="grid gap-3 sm:grid-cols-3">
        <Metric label="Published cases" value={coverage.published.toLocaleString()} detail={`${coverage.published_people.toLocaleString()} people`} />
        <Metric label="Records in source revision" value={coverage.source_records.toLocaleString()} detail={`Source updated ${formatDate(coverage.source_updated_at.slice(0, 10))}`} />
        <Metric label="Withheld" value={withheld.toLocaleString()} detail="Counted here, never shown" />
      </div>
      <dl className="mt-4 grid gap-x-6 gap-y-1 text-sm text-ink-soft sm:grid-cols-2">
        {rows.map(([label, count]) => (
          <div key={label}>
            <dt className="inline font-semibold">{label}: </dt>
            <dd className="inline">{count.toLocaleString()}</dd>
          </div>
        ))}
        {coverage.previous_revision && (
          <div className="sm:col-span-2">
            <dt className="inline font-semibold">Changes since the previous revision: </dt>
            <dd className="inline">
              {coverage.corrected.toLocaleString()} revised, {coverage.new.toLocaleString()} new,{" "}
              {coverage.removed.toLocaleString()} removed
            </dd>
          </div>
        )}
      </dl>
      <div className="mt-4">
        <AccountabilitySourceNote revision={coverage.revision} />
      </div>
    </Panel>
  );
}

export default async function AccountabilityPage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, offset, invalid } = readAccountabilityQuery(await searchParams);
  const data = invalid ? null : await load(filters, offset);
  const list = data?.list ?? null;
  const shownTo = list ? offset + list.cases.length : 0;
  const filtered = hasFilters(filters);

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Congressional accountability" title="Misconduct records and outcomes">
        Investigations, findings and consequences for members of Congress, as documented by GovTrack
        and linked to official Bioguide IDs. Records are shown as sourced, without scores or rankings.
      </PageBanner>

      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <DataState kind="partial" title="How to read these records">
          An investigation, settlement or resignation is not a finding of guilt, and a case that ended
          without a finding does not imply innocence. Only outcomes GovTrack marks as upheld, such as
          censure, conviction or a guilty plea, are highlighted. Records whose identity or revision
          history cannot be verified are withheld rather than guessed.
        </DataState>

        <Panel level={2} title="Filter records" eyebrow="GovTrack tags">
          <FilterForm filters={filters} list={list} />
        </Panel>

        {invalid ? (
          <DataState kind="error" title="These filters are invalid">
            Use a listed topic, outcome and status, and years from 1789 to 2100 with the start no later
            than the end. No results were substituted.{" "}
            <Link className={linkClass} href="/accountability">Clear filters</Link>
          </DataState>
        ) : !data || !list ? (
          <DataState kind="error" title="Accountability records could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded ? (
          <DataState kind="missing" title="This source revision has not been reconciled yet">
            No records are shown until the pinned GovTrack revision is reconciled to Bioguide IDs. This
            does not mean there are no records. Check the{" "}
            <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <>
            {list.cases.length === 0 ? (
              <DataState kind="empty" title="No matching records in this source.">
                {offset > 0 ? (
                  <Link className={linkClass} href={accountabilityPageHref(filters, 0)}>Return to the first page</Link>
                ) : filtered ? "Try different filters." : null}
              </DataState>
            ) : (
              <section aria-label="Accountability records" className="space-y-4">
                <p role="status" className="text-sm text-ink-muted">
                  Records {(offset + 1).toLocaleString()}–{shownTo.toLocaleString()} of {list.total.toLocaleString()}
                  {filtered ? ` matching · ${list.published_total.toLocaleString()} published in total` : " published"}
                  {" "}· most recent first action first
                </p>
                <AccountabilityCases cases={list.cases} />
                <nav aria-label="Accountability pages" className="flex items-center gap-5 py-3 text-sm font-semibold text-govblue-600">
                  {offset > 0 && <Link href={accountabilityPageHref(filters, Math.max(0, offset - PAGE_SIZE))}>Previous</Link>}
                  {shownTo < list.total && <Link href={accountabilityPageHref(filters, offset + PAGE_SIZE)}>Next</Link>}
                </nav>
              </section>
            )}
            {data.coverage.loaded && <Coverage coverage={data.coverage} />}
          </>
        )}
      </div>
    </main>
  );
}
