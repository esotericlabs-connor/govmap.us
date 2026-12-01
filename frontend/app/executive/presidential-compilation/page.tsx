import Link from "next/link";

import { DataState } from "@/components/dashboard/DataState";
import { formatDate } from "@/components/DetailKit";
import { ExecutiveNav, linkClass, Pager, SourceLink } from "@/components/ExecutiveKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet } from "@/lib/api";
import {
  executiveApiQuery,
  executivePageHref,
  NO_FILTERS,
  PAGE_SIZE,
  readExecutiveQuery,
} from "@/lib/executive.mjs";
import type { CompilationList } from "@/lib/executive-types";

export const dynamic = "force-dynamic";
export const metadata = {
  title: "Compilation of Presidential Documents",
  description: "The official GovInfo compilation of presidential statements, remarks and documents.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

const PATH = "/executive/presidential-compilation";

async function load(offset: number): Promise<CompilationList | null> {
  try {
    return await apiGet<CompilationList>(`/api/executive/presidential-compilation?${executiveApiQuery({}, offset)}`);
  } catch (error) {
    console.error("Presidential compilation could not be loaded", error);
    return null;
  }
}

export default async function PresidentialCompilationPage({ searchParams }: { searchParams: SearchParams }) {
  const { offset, invalid } = readExecutiveQuery(await searchParams, NO_FILTERS);
  const list = invalid ? null : await load(offset);

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Executive branch" title="Compilation of Presidential Documents">
        The official record of the President&rsquo;s public statements, remarks, messages and
        documents, published by the Government Publishing Office on GovInfo. Each issue links to its
        official GovInfo page.
      </PageBanner>

      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <ExecutiveNav current="compilation" />

        {invalid ? (
          <DataState kind="error" title="This page address is invalid">
            <Link className={linkClass} href={PATH}>Return to the first page</Link>
          </DataState>
        ) : !list ? (
          <DataState kind="error" title="The compilation could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded ? (
          <DataState kind="missing" title="The compilation has not been loaded yet">
            It loads once GovMap&rsquo;s GovInfo access is configured and the first full pass
            completes. Check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : list.packages.length === 0 ? (
          <DataState kind="empty" title="No compilation issues on this page.">
            {offset > 0 && (
              <Link className={linkClass} href={executivePageHref(PATH, {}, 0)}>Return to the first page</Link>
            )}
          </DataState>
        ) : (
          <section aria-label="Compilation issues" className="space-y-3">
            <p role="status" className="text-sm text-ink-muted">
              Issues {(offset + 1).toLocaleString()}–{(offset + list.packages.length).toLocaleString()} of{" "}
              {list.total.toLocaleString()} · newest first
              {list.checkpoint ? ` · changes checked through ${formatDate(list.checkpoint.slice(0, 10))}` : ""}
            </p>
            <ol className="divide-y divide-line rounded-2xl border border-line bg-panel px-5 shadow-card">
              {list.packages.map((item) => (
                <li key={item.package_id} className="py-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                    {[item.doc_class, item.package_id].filter(Boolean).join(" · ")}
                  </p>
                  <p className="mt-0.5">
                    <SourceLink url={item.govinfo_url}>{item.title ?? item.package_id}</SourceLink>
                  </p>
                  {item.date_issued && (
                    <p className="mt-0.5 text-xs text-ink-soft">Issued {formatDate(item.date_issued)}</p>
                  )}
                </li>
              ))}
            </ol>
            <Pager
              label="Compilation pages"
              offset={offset}
              shown={list.packages.length}
              total={list.total}
              pageSize={PAGE_SIZE}
              href={(next) => executivePageHref(PATH, {}, next)}
            />
          </section>
        )}

        <DataState kind="partial" title="What is included">
          Issue titles, dates and links only; the documents themselves are read on GovInfo. Executive
          orders and proclamations as published in the Federal Register are under{" "}
          <Link className={linkClass} href="/executive/documents">Documents &amp; rules</Link>.
        </DataState>
      </div>
    </main>
  );
}
