import Link from "next/link";

import { DataState } from "@/components/dashboard/DataState";
import { formatDate } from "@/components/DetailKit";
import { linkClass, SourceLink } from "@/components/ExecutiveKit";
import { JudicialNav, VacancyTable } from "@/components/JudicialKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet } from "@/lib/api";
import { ordinal } from "@/lib/bill-progress.mjs";
import { readExecutiveQuery } from "@/lib/executive.mjs";
import { VACANCY_KIND_LABELS, VACANCY_QUERY } from "@/lib/judicial.mjs";
import type { VacancyKind, VacancyList } from "@/lib/judicial-types";

export const dynamic = "force-dynamic";
export const metadata = {
  title: "Judicial vacancies",
  description: "Current and future federal judicial vacancies, judicial emergencies and confirmations, as U.S. Courts publishes them.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

const PATH = "/judicial/vacancies";

const KIND_NOTES: Record<VacancyKind, string> = {
  current: "Article III seats that are empty now.",
  future: "Departures judges have announced. These seats are still filled until the date shown.",
  emergency: "Vacancies the Judicial Conference designates as emergencies because of caseload or how long they have been open.",
  confirmation: "Nominees the Senate has confirmed this Congress.",
};

async function load(kind: VacancyKind): Promise<VacancyList | null> {
  try {
    return await apiGet<VacancyList>(`/api/judicial/vacancies?kind=${kind}`);
  } catch (error) {
    console.error("Judicial vacancies could not be loaded", error);
    return null;
  }
}

function KindTabs({ current }: { current: VacancyKind }) {
  return (
    <nav aria-label="Vacancy listings" className="flex flex-wrap gap-x-5 gap-y-2 border-b border-line text-sm font-semibold">
      {(Object.keys(VACANCY_KIND_LABELS) as VacancyKind[]).map((kind) => (
        <Link
          key={kind}
          href={kind === "current" ? PATH : `${PATH}?kind=${kind}`}
          aria-current={kind === current ? "page" : undefined}
          className={`-mb-px border-b-2 pb-2 ${
            kind === current ? "border-govnavy text-ink" : "border-transparent text-ink-soft hover:text-ink"
          }`}
        >
          {VACANCY_KIND_LABELS[kind]}
        </Link>
      ))}
    </nav>
  );
}

export default async function VacanciesPage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, invalid } = readExecutiveQuery(await searchParams, VACANCY_QUERY);
  const kind = (filters.kind || "current") as VacancyKind;
  const list = invalid ? null : await load(kind);
  const report = list?.report ?? null;

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Judicial branch" title="Judicial vacancies">
        The four listings U.S. Courts publishes for Article III judgeships, each shown as published.
      </PageBanner>

      <div className="mx-auto max-w-6xl space-y-7 px-6 pt-8">
        <JudicialNav current="vacancies" />
        <KindTabs current={kind} />

        {invalid ? (
          <DataState kind="error" title="This listing does not exist">
            Choose one of the listings above. <Link className={linkClass} href={PATH}>Current vacancies</Link>
          </DataState>
        ) : !list ? (
          <DataState kind="error" title="Vacancies could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded || !report ? (
          <DataState kind="missing" title={`${VACANCY_KIND_LABELS[kind]} have not been loaded yet`}>
            This does not mean there are none. Check the{" "}
            <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <section aria-label={VACANCY_KIND_LABELS[kind]} className="space-y-3">
            <p role="status" className="text-sm text-ink-muted">
              {report.published_total.toLocaleString()} listed as of {formatDate(report.as_of)}
              {report.congress ? ` · ${ordinal(report.congress)} Congress` : ""}
              {report.nominees_pending !== null ? ` · ${report.nominees_pending.toLocaleString()} with a nominee pending` : ""}
              {" · "}
              <SourceLink url={report.source_url}>U.S. Courts listing</SourceLink>
            </p>
            {report.stale && (
              <DataState kind="stale" title="This listing may be out of date">
                U.S. Courts has not published a newer listing in more than 45 days, so it may not reflect
                recent nominations, confirmations or departures.
              </DataState>
            )}
            <p className="text-sm text-ink-soft">{KIND_NOTES[kind]}</p>
            {list.vacancies.length === 0 ? (
              <DataState kind="empty" title="This listing has no entries." />
            ) : (
              <VacancyTable vacancies={list.vacancies} caption={VACANCY_KIND_LABELS[kind]} />
            )}
          </section>
        )}

        <DataState kind="partial" title="Where these numbers come from">
          Vacancies are taken only from U.S. Courts, never worked out from the FJC judge records. Courts
          are linked through a reviewed list of court names; a row without a link names a court that list
          does not cover yet. Columns appear only when U.S. Courts publishes them for that listing.
        </DataState>
      </div>
    </main>
  );
}
