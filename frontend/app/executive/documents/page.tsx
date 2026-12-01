import Link from "next/link";

import { DataState } from "@/components/dashboard/DataState";
import { Panel } from "@/components/dashboard/Panel";
import {
  controlClass,
  DocumentItems,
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
import {
  DOCUMENT_KIND_LABELS,
  DOCUMENT_QUERY,
  executiveApiQuery,
  executivePageHref,
  hasExecutiveFilters,
  PAGE_SIZE,
  readExecutiveQuery,
} from "@/lib/executive.mjs";
import type { DocumentList } from "@/lib/executive-types";

export const dynamic = "force-dynamic";
export const metadata = {
  title: "Presidential documents & rules",
  description:
    "Executive orders, proclamations, memoranda and agency rules as published in the Federal Register.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;
type Filters = Record<string, string>;

const PATH = "/executive/documents";

async function load(filters: Filters, offset: number): Promise<DocumentList | null> {
  try {
    return await apiGet<DocumentList>(`/api/executive/documents?${executiveApiQuery(filters, offset)}`);
  } catch (error) {
    console.error("Federal Register documents could not be loaded", error);
    return null;
  }
}

function DocumentFilters({ filters, list }: { filters: Filters; list: DocumentList | null }) {
  return (
    <FilterForm action={PATH} label="Filter documents" clear={hasExecutiveFilters(filters)}>
      <SelectField
        name="kind"
        label="Document type"
        value={filters.kind}
        options={facetOptions(DOCUMENT_KIND_LABELS, list?.kinds ?? [], "All types")}
      />
      <label className={labelClass}>
        Title or document number
        <input name="q" type="search" maxLength={200} defaultValue={filters.q} className={controlClass} />
      </label>
      <label className={labelClass}>
        Published from
        <input name="date_from" type="date" defaultValue={filters.date_from} className={controlClass} />
      </label>
      <label className={labelClass}>
        Published through
        <input name="date_to" type="date" defaultValue={filters.date_to} className={controlClass} />
      </label>
      {filters.agency_id && <input type="hidden" name="agency_id" value={filters.agency_id} />}
    </FilterForm>
  );
}

export default async function DocumentsPage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, offset, invalid } = readExecutiveQuery(await searchParams, DOCUMENT_QUERY);
  const list = invalid ? null : await load(filters, offset);
  const filtered = hasExecutiveFilters(filters);

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Executive branch" title="Presidential documents & rules">
        Executive orders, proclamations, memoranda and agency rules exactly as the Office of the Federal
        Register publishes them, with links to the official text.
      </PageBanner>

      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <ExecutiveNav current="documents" />

        <Panel level={2} title="Filter documents" eyebrow="Federal Register">
          <DocumentFilters filters={filters} list={list} />
          {filters.agency_id && !invalid && (
            <p className="mt-3 text-sm text-ink-soft">
              Limited to one Federal Register agency.{" "}
              <Link className={linkClass} href={executivePageHref(PATH, { ...filters, agency_id: "" }, 0)}>
                Show every agency
              </Link>
            </p>
          )}
        </Panel>

        {invalid ? (
          <DataState kind="error" title="These filters are invalid">
            Use a listed document type, real calendar dates with the start no later than the end, and
            search text of at most 200 characters. No results were substituted.{" "}
            <Link className={linkClass} href={PATH}>Clear filters</Link>
          </DataState>
        ) : !list ? (
          <DataState kind="error" title="Federal Register documents could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded ? (
          <DataState kind="missing" title="Federal Register documents have not been loaded yet">
            This does not mean nothing was published. Check the{" "}
            <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : list.documents.length === 0 ? (
          <DataState kind="empty" title="No documents match these filters.">
            {offset > 0 ? (
              <Link className={linkClass} href={executivePageHref(PATH, filters, 0)}>Return to the first page</Link>
            ) : filtered ? "Try different filters." : null}
          </DataState>
        ) : (
          <section aria-label="Federal Register documents" className="space-y-3">
            <p role="status" className="text-sm text-ink-muted">
              Documents {(offset + 1).toLocaleString()}–{(offset + list.documents.length).toLocaleString()} of{" "}
              {list.total.toLocaleString()}{filtered ? " matching" : ""} · newest publication first
            </p>
            <div className="rounded-2xl border border-line bg-panel px-5 shadow-card">
              <DocumentItems documents={list.documents} />
            </div>
            <Pager
              label="Document pages"
              offset={offset}
              shown={list.documents.length}
              total={list.total}
              pageSize={PAGE_SIZE}
              href={(next) => executivePageHref(PATH, filters, next)}
            />
          </section>
        )}

        <DataState kind="partial" title="What is included">
          Presidential documents published since January 20, 2021, and final and proposed rules
          published since January 1, 2025. Notices are not collected. Corrections are linked to the
          document they correct.
        </DataState>
      </div>
    </main>
  );
}
