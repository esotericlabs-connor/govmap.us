import Link from "next/link";

import { DataState } from "@/components/dashboard/DataState";
import { Panel } from "@/components/dashboard/Panel";
import {
  controlClass,
  facetOptions,
  FilterForm,
  labelClass,
  linkClass,
  Pager,
  SelectField,
} from "@/components/ExecutiveKit";
import { JudgeTable, JudicialNav } from "@/components/JudicialKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet } from "@/lib/api";
import {
  executiveApiQuery,
  executivePageHref,
  hasExecutiveFilters,
  PAGE_SIZE,
  readExecutiveQuery,
} from "@/lib/executive.mjs";
import { courtHref, JUDGE_QUERY, SERVICE_STATUS_LABELS } from "@/lib/judicial.mjs";
import type { JudgeList } from "@/lib/judicial-types";

export const dynamic = "force-dynamic";
export const metadata = {
  title: "Federal judges",
  description: "Article III judges from the Federal Judicial Center's Biographical Directory, with their service.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;
type Filters = Record<string, string>;

const PATH = "/judicial/judges";

async function load(filters: Filters, offset: number): Promise<JudgeList | null> {
  try {
    return await apiGet<JudgeList>(`/api/judicial/judges?${executiveApiQuery(filters, offset)}`);
  } catch (error) {
    console.error("Judges could not be loaded", error);
    return null;
  }
}

export default async function JudgesPage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, offset, invalid } = readExecutiveQuery(await searchParams, JUDGE_QUERY);
  const list = invalid ? null : await load(filters, offset);
  const filtered = hasExecutiveFilters(filters);
  const court = list?.judges.find((judge) => judge.court?.code === filters.court)?.court ?? null;

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Judicial branch" title="Federal judges">
        Every Article III judge in the Federal Judicial Center&rsquo;s Biographical Directory, listed by
        their most recent judicial service.
      </PageBanner>

      <div className="mx-auto max-w-6xl space-y-7 px-6 pt-8">
        <JudicialNav current="judges" />

        <Panel level={2} title="Filter judges" eyebrow="Federal Judicial Center">
          <FilterForm action={PATH} label="Filter judges" clear={filtered}>
            <label className={`${labelClass} lg:col-span-2`}>
              Judge name
              <input name="q" type="search" maxLength={200} defaultValue={filters.q} className={controlClass} />
            </label>
            <SelectField
              name="status"
              label="Status"
              value={filters.status}
              options={facetOptions(SERVICE_STATUS_LABELS, list?.statuses ?? [], "Any status")}
            />
            {filters.court && <input type="hidden" name="court" value={filters.court} />}
          </FilterForm>
          {filters.court && (
            <p className="mt-3 text-sm text-ink-soft">
              Showing judges whose most recent service is on{" "}
              {court ? <Link className={linkClass} href={courtHref(court.code)}>{court.name}</Link> : `court ${filters.court}`}.{" "}
              <Link className={linkClass} href={executivePageHref(PATH, { ...filters, court: "" }, 0)}>All courts</Link>
            </p>
          )}
        </Panel>

        {invalid ? (
          <DataState kind="error" title="These filters are invalid">
            Use a listed status, a court code from the court list and a name of at most 200 characters.
            No results were substituted. <Link className={linkClass} href={PATH}>Clear filters</Link>
          </DataState>
        ) : !list ? (
          <DataState kind="error" title="Judges could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded ? (
          <DataState kind="missing" title="The FJC directory has not been loaded yet">
            Check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : list.judges.length === 0 ? (
          <DataState kind="empty" title="No judges match these filters.">
            {offset > 0 ? (
              <Link className={linkClass} href={executivePageHref(PATH, filters, 0)}>Return to the first page</Link>
            ) : filtered ? "Try different filters." : null}
          </DataState>
        ) : (
          <section aria-label="Judges" className="space-y-3">
            <p role="status" className="text-sm text-ink-muted">
              Judges {(offset + 1).toLocaleString()}–{(offset + list.judges.length).toLocaleString()} of{" "}
              {list.total.toLocaleString()}{filtered ? " matching" : ""} · by last name
            </p>
            <JudgeTable judges={list.judges} caption="Federal judges and their most recent service" />
            <Pager
              label="Judge pages"
              offset={offset}
              shown={list.judges.length}
              total={list.total}
              pageSize={PAGE_SIZE}
              href={(next) => executivePageHref(PATH, filters, next)}
            />
          </section>
        )}

        <DataState kind="partial" title="How to read this list">
          Status comes from the FJC service record: a recorded termination makes a judge former, and a
          senior-status date makes them senior. &ldquo;Appointed by&rdquo; is the appointing President.
          Magistrate and bankruptcy judges are not Article III judges and are not in this directory.
        </DataState>
      </div>
    </main>
  );
}
