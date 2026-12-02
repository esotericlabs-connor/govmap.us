import Link from "next/link";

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
  SourceLink,
} from "@/components/ExecutiveKit";
import { JudicialNav } from "@/components/JudicialKit";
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
import { judgeHref } from "@/lib/judicial.mjs";
import type { JudicialNomination, JudicialNominationList } from "@/lib/judicial-types";

export const dynamic = "force-dynamic";
export const metadata = {
  title: "Judicial nominations",
  description: "Nominations to the federal courts the President has sent to the Senate this Congress, from Congress.gov.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;
type Filters = Record<string, string>;

const PATH = "/judicial/nominations";

async function load(filters: Filters, offset: number): Promise<JudicialNominationList | null> {
  try {
    return await apiGet<JudicialNominationList>(`/api/judicial/nominations?${executiveApiQuery(filters, offset)}`);
  } catch (error) {
    console.error("Judicial nominations could not be loaded", error);
    return null;
  }
}

function NominationItem({ nomination }: { nomination: JudicialNomination }) {
  return (
    <li className="py-3">
      <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
        {nomination.citation} · {NOMINATION_STATUS_LABELS[nomination.status]}
      </p>
      <Link className={`${linkClass} mt-0.5 block`} href={nominationHref(nomination.congress, nomination.citation)}>
        {nomination.description ?? nomination.citation}
      </Link>
      <p className="mt-0.5 text-xs text-ink-soft">
        {nomination.received_date ? `Received ${formatDate(nomination.received_date)} · ` : ""}
        <SourceLink url={nomination.congress_gov_url}>Congress.gov</SourceLink>
      </p>
      {nomination.latest_action_text && (
        <p className="mt-1 text-sm text-ink">
          {nomination.latest_action_date && (
            <span className="font-semibold">{formatDate(nomination.latest_action_date)}: </span>
          )}
          {nomination.latest_action_text}
        </p>
      )}
      {nomination.fjc_nid !== null && (
        <p className="mt-1 text-sm text-ink-soft">
          <Link className={linkClass} href={judgeHref(nomination.fjc_nid)}>FJC judge record</Link>
          {nomination.fjc_commission_date
            ? ` · commissioned ${formatDate(nomination.fjc_commission_date)}`
            : " · no commission recorded yet"}
        </p>
      )}
    </li>
  );
}

export default async function JudicialNominationsPage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, offset, invalid } = readExecutiveQuery(await searchParams, NOMINATION_QUERY);
  const list = invalid ? null : await load(filters, offset);
  const filtered = hasExecutiveFilters(filters);

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Judicial branch" title="Judicial nominations">
        Nominations to the federal courts the President has sent to the Senate this Congress, with the
        latest recorded action, from Congress.gov.
      </PageBanner>

      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <JudicialNav current="nominations" />

        <Panel level={2} title="Filter nominations" eyebrow="Congress.gov">
          <FilterForm action={PATH} label="Filter judicial nominations" clear={filtered}>
            <SelectField
              name="status"
              label="Status"
              value={filters.status}
              options={facetOptions(NOMINATION_STATUS_LABELS, list?.statuses ?? [], "Any status")}
            />
            <label className={`${labelClass} lg:col-span-2`}>
              Nominee, court or citation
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
          <DataState kind="error" title="Judicial nominations could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded ? (
          <DataState kind="missing" title="Nominations for this Congress have not been loaded yet">
            This does not mean none were made. Check the{" "}
            <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : list.nominations.length === 0 ? (
          <DataState kind="empty" title="No judicial nominations match these filters.">
            {offset > 0 ? (
              <Link className={linkClass} href={executivePageHref(PATH, filters, 0)}>Return to the first page</Link>
            ) : filtered ? "Try different filters." : null}
          </DataState>
        ) : (
          <section aria-label="Judicial nominations" className="space-y-3">
            <p role="status" className="text-sm text-ink-muted">
              Nominations {(offset + 1).toLocaleString()}–{(offset + list.nominations.length).toLocaleString()} of{" "}
              {list.total.toLocaleString()}{filtered ? " matching" : ""} · {ordinal(list.congress)} Congress ·
              most recently received first
            </p>
            <ol className="divide-y divide-line rounded-2xl border border-line bg-panel px-5 shadow-card">
              {list.nominations.map((nomination) => (
                <NominationItem key={nomination.citation} nomination={nomination} />
              ))}
            </ol>
            <Pager
              label="Judicial nomination pages"
              offset={offset}
              shown={list.nominations.length}
              total={list.total}
              pageSize={PAGE_SIZE}
              href={(next) => executivePageHref(PATH, filters, next)}
            />
          </section>
        )}

        <DataState kind="partial" title="How to read these nominations">
          These are the nominations Congress.gov files under &ldquo;The Judiciary&rdquo;. Confirmation is
          not the start of service: a judge serves from the commission date the FJC records. A nomination
          links to an FJC judge record only through a reviewed mapping, never by matching names. Every
          civilian nomination, including these, is listed under{" "}
          <Link className={linkClass} href="/executive/nominations">Senate nominations</Link>.
        </DataState>
      </div>
    </main>
  );
}
