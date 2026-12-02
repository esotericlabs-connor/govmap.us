import Link from "next/link";

import { DataState } from "@/components/dashboard/DataState";
import { Panel } from "@/components/dashboard/Panel";
import { formatDate } from "@/components/DetailKit";
import {
  controlClass,
  ExecutiveNav,
  facetOptions,
  FilterForm,
  labelClass,
  linkClass,
  Pager,
  SelectField,
} from "@/components/ExecutiveKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet } from "@/lib/api";
import { ordinal } from "@/lib/bill-progress.mjs";
import {
  executiveApiQuery,
  executivePageHref,
  hasExecutiveFilters,
  NOMINATION_QUERY,
  NOMINATION_STATUS_LABELS,
  nominationHref,
  PAGE_SIZE,
  readExecutiveQuery,
} from "@/lib/executive.mjs";
import type { NominationList, NominationListItem } from "@/lib/executive-types";

export const dynamic = "force-dynamic";
export const metadata = {
  title: "Senate nominations",
  description: "Civilian nominations the President has sent to the Senate this Congress, from Congress.gov.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;
type Filters = Record<string, string>;

const PATH = "/executive/nominations";

async function load(filters: Filters, offset: number): Promise<NominationList | null> {
  try {
    return await apiGet<NominationList>(`/api/executive/nominations?${executiveApiQuery(filters, offset)}`);
  } catch (error) {
    console.error("Nominations could not be loaded", error);
    return null;
  }
}

function NominationItem({ nomination }: { nomination: NominationListItem }) {
  return (
    <li className="py-3">
      <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
        {nomination.citation} · {NOMINATION_STATUS_LABELS[nomination.status]}
        {nomination.nominee_count > 1 ? ` · ${nomination.nominee_count.toLocaleString()} nominees` : ""}
      </p>
      <Link className={`${linkClass} mt-0.5 block`} href={nominationHref(nomination.congress, nomination.citation)}>
        {nomination.description ?? nomination.citation}
      </Link>
      <p className="mt-0.5 text-xs text-ink-soft">
        {[
          nomination.organization,
          nomination.received_date ? `Received ${formatDate(nomination.received_date)}` : null,
        ].filter(Boolean).join(" · ")}
      </p>
      {nomination.latest_action_text && (
        <p className="mt-1 text-sm text-ink">
          {nomination.latest_action_date && (
            <span className="font-semibold">{formatDate(nomination.latest_action_date)}: </span>
          )}
          {nomination.latest_action_text}
        </p>
      )}
    </li>
  );
}

export default async function NominationsPage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, offset, invalid } = readExecutiveQuery(await searchParams, NOMINATION_QUERY);
  const list = invalid ? null : await load(filters, offset);
  const filtered = hasExecutiveFilters(filters);
  const congress = list?.nominations[0]?.congress;

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Executive branch" title="Senate nominations">
        Civilian nominations the President has sent to the Senate for confirmation this Congress, with
        every recorded action, from Congress.gov.
      </PageBanner>

      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <ExecutiveNav current="nominations" />

        <Panel level={2} title="Filter nominations" eyebrow="Congress.gov">
          <FilterForm action={PATH} label="Filter nominations" clear={filtered}>
            <SelectField
              name="status"
              label="Status"
              value={filters.status}
              options={facetOptions(NOMINATION_STATUS_LABELS, list?.statuses ?? [], "Any status")}
            />
            <label className={`${labelClass} lg:col-span-2`}>
              Position, organization or citation
              <input name="q" type="search" maxLength={200} defaultValue={filters.q} className={controlClass} />
            </label>
          </FilterForm>
        </Panel>

        {invalid ? (
          <DataState kind="error" title="These filters are invalid">
            Use a listed status and search text of at most 200 characters. No results were substituted.{" "}
            <Link className={linkClass} href={PATH}>Clear filters</Link>
          </DataState>
        ) : !list ? (
          <DataState kind="error" title="Nominations could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded ? (
          <DataState kind="missing" title="Nominations for this Congress have not been loaded yet">
            This does not mean none were made. Check the{" "}
            <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : list.nominations.length === 0 ? (
          <DataState kind="empty" title="No nominations match these filters.">
            {offset > 0 ? (
              <Link className={linkClass} href={executivePageHref(PATH, filters, 0)}>Return to the first page</Link>
            ) : filtered ? "Try different filters." : null}
          </DataState>
        ) : (
          <section aria-label="Nominations" className="space-y-3">
            <p role="status" className="text-sm text-ink-muted">
              Nominations {(offset + 1).toLocaleString()}–{(offset + list.nominations.length).toLocaleString()} of{" "}
              {list.total.toLocaleString()}{filtered ? " matching" : ""}
              {congress ? ` · ${ordinal(congress)} Congress` : ""} · most recently received first
            </p>
            <ol className="divide-y divide-line rounded-2xl border border-line bg-panel px-5 shadow-card">
              {list.nominations.map((nomination) => (
                <NominationItem key={nomination.citation} nomination={nomination} />
              ))}
            </ol>
            <Pager
              label="Nomination pages"
              offset={offset}
              shown={list.nominations.length}
              total={list.total}
              pageSize={PAGE_SIZE}
              href={(next) => executivePageHref(PATH, filters, next)}
            />
          </section>
        )}

        <DataState kind="partial" title="How to read the status">
          Status is derived from the actions Congress.gov records. &ldquo;Received, no committee
          report&rdquo; means no committee report or final Senate outcome has been recorded yet.
          Military nominations are not included; civilian lists, such as Foreign Service lists, are.
          Nominations to the federal courts are also listed under{" "}
          <Link className={linkClass} href="/judicial/nominations">judicial nominations</Link>.
          Recent actions can take a few days to appear.
        </DataState>
      </div>
    </main>
  );
}
