import Link from "next/link";

import { DataState, FreshnessBadge } from "@/components/dashboard/DataState";
import { Metric, Panel } from "@/components/dashboard/Panel";
import { formatDate } from "@/components/DetailKit";
import {
  controlClass,
  EXECUTIVE_SOURCE_LABELS,
  ExecutiveNav,
  FilterForm,
  labelClass,
  linkClass,
  Pager,
  SelectField,
} from "@/components/ExecutiveKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet, HttpError } from "@/lib/api";
import { ordinal } from "@/lib/bill-progress.mjs";
import {
  AGENCY_QUERY,
  AGENCY_SORT_LABELS,
  agencyHref,
  BRANCH_LABELS,
  executiveApiQuery,
  executivePageHref,
  fiscalYearCoverage,
  formatMoneyScaled,
  hasExecutiveFilters,
  PAGE_SIZE,
  readExecutiveQuery,
} from "@/lib/executive.mjs";
import type { AgencyList, ExecutiveOverview } from "@/lib/executive-types";
import { classifyFreshness, describeCadence, formatAge, parseFreshnessReferenceTime } from "@/lib/freshness.mjs";

// Rendered on demand — the backend isn't reachable during the image build.
export const dynamic = "force-dynamic";
export const metadata = {
  title: "Executive branch",
  description:
    "Federal agencies and their budgets from USAspending, with the presidential documents, rules and Senate nominations of the Executive branch.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;
type Filters = Record<string, string>;

const sum = (facets: { count: number }[]) => facets.reduce((total, facet) => total + facet.count, 0);

async function loadOverview(): Promise<{ overview: ExecutiveOverview; nowMs: number } | null> {
  try {
    const overview = await apiGet<ExecutiveOverview>("/api/executive/overview");
    return { overview, nowMs: parseFreshnessReferenceTime(overview.generated_at) };
  } catch (error) {
    console.error("Executive overview could not be loaded", error);
    return null;
  }
}

async function loadAgencies(filters: Filters, offset: number): Promise<AgencyList | "unavailable-year" | null> {
  try {
    return await apiGet<AgencyList>(`/api/executive/agencies?${executiveApiQuery(filters, offset)}`);
  } catch (error) {
    // The only 404 here is a fiscal year that has not been loaded.
    if (error instanceof HttpError && error.status === 404) return "unavailable-year";
    console.error("Executive agencies could not be loaded", error);
    return null;
  }
}

function Summary({ overview }: { overview: ExecutiveOverview }) {
  const fiscalYear = overview.reference_fiscal_year;
  const nominations = sum(overview.nominations_by_status);
  const confirmed = overview.nominations_by_status.find((facet) => facet.value === "confirmed")?.count ?? 0;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Metric
        label="Agencies"
        value={sum(overview.agencies_by_branch).toLocaleString()}
        detail="USAspending top-tier agencies, all branches"
      />
      <Metric
        label={fiscalYear ? `FY ${fiscalYear} budgetary resources` : "Budgetary resources"}
        value={formatMoneyScaled(overview.reference_budgetary_resources)}
        detail={fiscalYear
          ? `${formatMoneyScaled(overview.reference_obligated)} obligated${overview.reference_fiscal_year_complete ? "" : " · year in progress"}`
          : "Not loaded yet"}
      />
      <Metric
        label="Federal Register documents"
        value={sum(overview.documents_by_kind).toLocaleString()}
        detail={overview.documents_since ? `Published since ${formatDate(overview.documents_since)}` : "Not loaded yet"}
        href="/executive/documents"
      />
      <Metric
        label={`Nominations, ${ordinal(overview.nominations_congress)} Congress`}
        value={nominations.toLocaleString()}
        detail={`${confirmed.toLocaleString()} confirmed${
          overview.nominations_backlog ? ` · ${overview.nominations_backlog.toLocaleString()} still syncing` : ""
        }`}
        href="/executive/nominations"
      />
    </div>
  );
}

function Sources({ overview, nowMs }: { overview: ExecutiveOverview; nowMs: number }) {
  return (
    <Panel level={2} title="Sources and freshness" eyebrow="Transparency">
      <ul className="divide-y divide-line text-sm">
        {overview.sources.map((source) => (
          <li key={source.source} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5">
            <span className="font-semibold text-ink">
              {EXECUTIVE_SOURCE_LABELS[source.source] ?? source.source}
              <span className="ml-2 font-normal text-ink-muted">{describeCadence(source.source)}</span>
            </span>
            <FreshnessBadge state={classifyFreshness(source.source, source.last_success, nowMs)}>
              {source.last_success ? formatAge(source.last_success, nowMs) : null}
            </FreshnessBadge>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-ink-soft">
        {overview.fr_agencies_linked.toLocaleString()} of {overview.fr_agencies.toLocaleString()} Federal
        Register agencies are linked to a USAspending agency through a reviewed crosswalk; the rest are
        listed without a budget link rather than matched by name.{" "}
        <Link className={linkClass} href="/status">Data pipeline status</Link>
      </p>
    </Panel>
  );
}

function AgencyFilters({ filters, list }: { filters: Filters; list: AgencyList | null }) {
  return (
    <FilterForm action="/executive" label="Filter agencies" clear={hasExecutiveFilters(filters)}>
      <label className={labelClass}>
        Agency name
        <input name="q" type="search" maxLength={200} defaultValue={filters.q} className={controlClass} />
      </label>
      <SelectField
        name="branch"
        label="Branch"
        value={filters.branch}
        options={[
          { value: "", label: "All branches" },
          ...Object.entries(BRANCH_LABELS).map(([value, label]) => ({ value, label })),
        ]}
      />
      <SelectField
        name="fiscal_year"
        label="Fiscal year"
        value={filters.fiscal_year}
        options={[
          { value: "", label: "Latest complete year" },
          ...(list?.available_fiscal_years ?? []).map((year) => ({ value: String(year), label: `FY ${year}` })),
        ]}
      />
      <SelectField
        name="sort"
        label="Sort by"
        value={filters.sort}
        options={Object.entries(AGENCY_SORT_LABELS).map(([value, label]) => ({ value, label }))}
      />
    </FilterForm>
  );
}

function AgencyTable({ list }: { list: AgencyList }) {
  return (
    <div className="overflow-x-auto rounded-2xl border border-line bg-panel shadow-card">
      <table className="w-full min-w-[42rem] text-left text-sm">
        <caption className="sr-only">Federal agencies with FY {list.fiscal_year} budget figures</caption>
        <thead className="border-b border-line text-[11px] uppercase tracking-wider text-ink-muted">
          <tr>
            <th scope="col" className="px-4 py-3 font-semibold">Agency</th>
            <th scope="col" className="px-4 py-3 text-right font-semibold">Budgetary resources</th>
            <th scope="col" className="px-4 py-3 text-right font-semibold">Obligated</th>
            <th scope="col" className="px-4 py-3 text-right font-semibold">Outlays</th>
            <th scope="col" className="px-4 py-3 text-right font-semibold">FR documents</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {list.agencies.map((agency) => (
            <tr key={agency.toptier_code}>
              <th scope="row" className="px-4 py-3 font-normal">
                <Link className={linkClass} href={agencyHref(agency.toptier_code)}>{agency.name}</Link>
                <span className="block text-xs text-ink-muted">
                  {[agency.abbreviation, BRANCH_LABELS[agency.branch]].filter(Boolean).join(" · ")}
                  {agency.fiscal_year !== null && agency.latest_period !== 12
                    ? ` · ${fiscalYearCoverage(agency.fiscal_year, agency.latest_period)}`
                    : ""}
                </span>
              </th>
              <td className="px-4 py-3 text-right tabular-nums">{formatMoneyScaled(agency.budgetary_resources)}</td>
              <td className="px-4 py-3 text-right tabular-nums">{formatMoneyScaled(agency.obligated)}</td>
              <td className="px-4 py-3 text-right tabular-nums">{formatMoneyScaled(agency.outlayed)}</td>
              <td className="px-4 py-3 text-right tabular-nums">{agency.documents.toLocaleString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default async function ExecutivePage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, offset, invalid } = readExecutiveQuery(await searchParams, AGENCY_QUERY);
  const [summary, response] = await Promise.all([
    loadOverview(),
    invalid ? Promise.resolve(null) : loadAgencies(filters, offset),
  ]);
  const unavailableYear = response === "unavailable-year";
  const list = response === "unavailable-year" ? null : response;
  const filtered = hasExecutiveFilters(filters);

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Executive branch" title="The White House & federal agencies">
        Every federal agency with its budget as reported to USAspending, alongside the presidential
        documents, rules and Senate nominations published by official sources.
      </PageBanner>

      <div className="mx-auto max-w-6xl space-y-7 px-6 pt-8">
        <ExecutiveNav current="overview" />

        {summary ? (
          <Summary overview={summary.overview} />
        ) : (
          <DataState kind="error" title="The Executive summary could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        )}

        <DataState kind="planned" title="Leadership: who runs each agency">
          No official source publishes a machine-readable roster of the Cabinet and agency heads with
          stable identifiers, so GovMap leaves this out rather than compile one by hand. Senate-confirmed
          appointments appear under <Link className={linkClass} href="/executive/nominations">nominations</Link>.
        </DataState>

        <Panel level={2} title="Agency directory" eyebrow="USAspending">
          <AgencyFilters filters={filters} list={list} />
        </Panel>

        {invalid ? (
          <DataState kind="error" title="These filters are invalid">
            Use a listed branch, fiscal year and sort order, and a name of at most 200 characters. No
            results were substituted. <Link className={linkClass} href="/executive">Clear filters</Link>
          </DataState>
        ) : unavailableYear ? (
          <DataState kind="missing" title={`No agency budgets are loaded for FY ${filters.fiscal_year}`}>
            <Link className={linkClass} href="/executive">Show the latest year</Link>
          </DataState>
        ) : !list ? (
          <DataState kind="error" title="Agencies could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded ? (
          <DataState kind="missing" title="Agency budgets have not been loaded yet">
            This does not mean there are no agencies. Check the{" "}
            <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : list.agencies.length === 0 ? (
          <DataState kind="empty" title="No agencies match these filters.">
            {offset > 0 ? (
              <Link className={linkClass} href={executivePageHref("/executive", filters, 0)}>Return to the first page</Link>
            ) : filtered ? "Try different filters." : null}
          </DataState>
        ) : (
          <section aria-label="Federal agencies" className="space-y-3">
            <p role="status" className="text-sm text-ink-muted">
              Agencies {(offset + 1).toLocaleString()}–{(offset + list.agencies.length).toLocaleString()} of{" "}
              {list.total.toLocaleString()}
              {list.fiscal_year
                ? ` · amounts for FY ${list.fiscal_year}${list.fiscal_year_complete ? "" : ", a year still in progress"}`
                : ""}
            </p>
            <AgencyTable list={list} />
            <Pager
              label="Agency pages"
              offset={offset}
              shown={list.agencies.length}
              total={list.total}
              pageSize={PAGE_SIZE}
              href={(next) => executivePageHref("/executive", filters, next)}
            />
            <p className="text-xs text-ink-muted">
              Budgetary resources are what an agency could spend in the year, obligations what it
              committed and outlays what it paid. USAspending also lists legislative and judicial
              agencies, so they are included and labelled by branch.
            </p>
          </section>
        )}

        {summary && <Sources overview={summary.overview} nowMs={summary.nowMs} />}
      </div>
    </main>
  );
}
