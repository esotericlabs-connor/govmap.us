import Link from "next/link";

import { ChartFigure } from "@/components/dashboard/ChartFigure";
import { DataState } from "@/components/dashboard/DataState";
import { Panel } from "@/components/dashboard/Panel";
import { formatDate } from "@/components/DetailKit";
import {
  controlClass,
  facetOptions,
  FilterForm,
  labelClass,
  linkClass,
  Pager,
  SelectField,
} from "@/components/ExecutiveKit";
import { DailyBars, JudicialNav, OpinionItems } from "@/components/JudicialKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet } from "@/lib/api";
import {
  executiveApiQuery,
  executivePageHref,
  hasExecutiveFilters,
  PAGE_SIZE,
  readExecutiveQuery,
} from "@/lib/executive.mjs";
import { COURT_KIND_LABELS, OPINION_QUERY, summarizeDaily } from "@/lib/judicial.mjs";
import type { CourtOpinionList, CourtOpinionTrend } from "@/lib/judicial-types";

export const dynamic = "force-dynamic";
export const metadata = {
  title: "Court opinions",
  description: "Recent opinions of the federal courts of appeals, district, bankruptcy and national courts, as published on GovInfo.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;
type Filters = Record<string, string>;

const PATH = "/judicial/opinions";

async function loadList(filters: Filters, offset: number): Promise<CourtOpinionList | null> {
  try {
    return await apiGet<CourtOpinionList>(`/api/judicial/opinions?${executiveApiQuery(filters, offset)}`);
  } catch (error) {
    console.error("Court opinions could not be loaded", error);
    return null;
  }
}

async function loadTrend(): Promise<CourtOpinionTrend | null> {
  try {
    return await apiGet<CourtOpinionTrend>("/api/judicial/opinions/trends");
  } catch (error) {
    console.error("Court opinion trend could not be loaded", error);
    return null;
  }
}

function Trend({ trend }: { trend: CourtOpinionTrend }) {
  const { total, busiest } = summarizeDaily(trend.days);
  return (
    <Panel level={2} title="Publishing activity" eyebrow={`Last ${trend.days.length} days`}>
      <ChartFigure
        title="Case packages by date issued"
        period={`Since ${formatDate(trend.since)}`}
        summary={total === 0
          ? "No case packages issued in this window are on file."
          : `${total.toLocaleString()} case packages were issued in this window${
            busiest ? `; the busiest day was ${formatDate(busiest.day)} with ${busiest.count.toLocaleString()}` : ""}.`}
        source="GovInfo United States Courts Opinions collection"
        coverage="Every court GovInfo publishes for; a package can hold several opinions in one case. Recent days fill in as courts publish."
        table={{
          head: ["Date issued", "Case packages"],
          rows: trend.days.map((entry) => [formatDate(entry.day), entry.count.toLocaleString()]),
        }}
      >
        <DailyBars days={trend.days} />
      </ChartFigure>
    </Panel>
  );
}

export default async function OpinionsPage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, offset, invalid } = readExecutiveQuery(await searchParams, OPINION_QUERY);
  const [list, trend] = await Promise.all([
    invalid ? Promise.resolve(null) : loadList(filters, offset),
    loadTrend(),
  ]);
  const filtered = hasExecutiveFilters(filters);
  const unlisted = list?.court_kinds.find((facet) => facet.value === "unlisted")?.count ?? 0;

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Judicial branch" title="Court opinions">
        Recent opinions of the federal courts as published in GovInfo&rsquo;s United States Courts Opinions
        collection, each linked to the official record.
      </PageBanner>

      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <JudicialNav current="opinions" />

        {trend?.loaded && <Trend trend={trend} />}

        <Panel level={2} title="Filter opinions" eyebrow="GovInfo">
          <FilterForm action={PATH} label="Filter court opinions" clear={filtered}>
            <SelectField
              name="kind"
              label="Kind of court"
              value={filters.kind}
              options={facetOptions(COURT_KIND_LABELS, list?.court_kinds ?? [], "All courts")}
            />
            <label className={`${labelClass} lg:col-span-2`}>
              Case name or number
              <input name="q" type="search" maxLength={200} defaultValue={filters.q} className={controlClass} />
            </label>
            {filters.court && <input type="hidden" name="court" value={filters.court} />}
          </FilterForm>
          {filters.court && (
            <p className="mt-3 text-sm text-ink-soft">
              Showing opinions from court {filters.court}.{" "}
              <Link className={linkClass} href={executivePageHref(PATH, { ...filters, court: "" }, 0)}>All courts</Link>
            </p>
          )}
        </Panel>

        {invalid ? (
          <DataState kind="error" title="These filters are invalid">
            Use a listed kind of court, a court code from the court list and search text of at most 200
            characters. No results were substituted. <Link className={linkClass} href={PATH}>Clear filters</Link>
          </DataState>
        ) : !list ? (
          <DataState kind="error" title="Court opinions could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded ? (
          <DataState kind="missing" title="Court opinions have not been loaded yet">
            Check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : list.packages.length === 0 ? (
          <DataState kind="empty" title="No opinions match these filters.">
            {offset > 0 ? (
              <Link className={linkClass} href={executivePageHref(PATH, filters, 0)}>Return to the first page</Link>
            ) : filtered ? "Try different filters." : null}
          </DataState>
        ) : (
          <section aria-label="Court opinions" className="space-y-3">
            <p role="status" className="text-sm text-ink-muted">
              Case packages {(offset + 1).toLocaleString()}–{(offset + list.packages.length).toLocaleString()} of{" "}
              {list.total.toLocaleString()}{filtered ? " matching" : ""} · newest first
            </p>
            <div className="rounded-2xl border border-line bg-panel px-5 shadow-card">
              <OpinionItems packages={list.packages} />
            </div>
            <Pager
              label="Court opinion pages"
              offset={offset}
              shown={list.packages.length}
              total={list.total}
              pageSize={PAGE_SIZE}
              href={(next) => executivePageHref(PATH, filters, next)}
            />
          </section>
        )}

        {list?.loaded && list.backlog_days !== null && list.backlog_days > 0 && (
          <DataState kind="partial" title="Still catching up">
            GovMap is still loading earlier GovInfo publications: {list.backlog_days.toLocaleString()} more
            day{list.backlog_days === 1 ? "" : "s"} to go{list.checkpoint ? `, checked through ${formatDate(list.checkpoint)}` : ""}.
          </DataState>
        )}

        <DataState kind="partial" title="What this covers">
          GovMap keeps case packages GovInfo added or updated in the last{" "}
          {(list?.retention_days ?? 120).toLocaleString()} days and links each to GovInfo for its opinions;
          it does not store, summarize or interpret opinion text, and it does not use PACER. Not every court
          publishes on GovInfo.
          {unlisted > 0 ? ` ${unlisted.toLocaleString()} matching packages come from courts outside GovMap’s court list and are shown without a court link.` : ""}
        </DataState>
      </div>
    </main>
  );
}
