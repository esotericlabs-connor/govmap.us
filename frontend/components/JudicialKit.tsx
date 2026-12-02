/**
 * Shared pieces of the Judicial workspace: the sub-navigation, judge, vacancy
 * and opinion lists, and the daily opinion chart. Filter forms, paging and
 * outbound links come from ExecutiveKit so both workspaces behave alike.
 */

import Link from "next/link";
import type { ReactNode } from "react";

import { formatDate } from "@/components/DetailKit";
import { linkClass, SourceLink } from "@/components/ExecutiveKit";
import { formatWeek, labeledIndexes, niceScale, percentOf } from "@/lib/chart-scales.mjs";
import { courtHref, judgeHref, lifeYears, SERVICE_STATUS_LABELS } from "@/lib/judicial.mjs";
import type { CourtOpinion, CourtRef, JudgeListItem, Vacancy } from "@/lib/judicial-types";

/** Display names for the Judicial sources, keyed by registered source name. */
export const JUDICIAL_SOURCE_LABELS: Readonly<Record<string, string>> = {
  fjc_judges: "FJC Biographical Directory of Article III judges",
  uscourts_vacancies: "U.S. Courts vacancy listings",
  congress_nominations: "Congress.gov nominations",
  govinfo_uscourts: "GovInfo United States Courts Opinions",
  supreme_court_opinions: "Supreme Court slip opinions",
};

const PAGES = [
  { id: "overview", href: "/judicial", label: "Overview" },
  { id: "judges", href: "/judicial/judges", label: "Judges" },
  { id: "courts", href: "/judicial/courts", label: "Courts" },
  { id: "vacancies", href: "/judicial/vacancies", label: "Vacancies" },
  { id: "nominations", href: "/judicial/nominations", label: "Nominations" },
  { id: "opinions", href: "/judicial/opinions", label: "Court opinions" },
  { id: "supreme-court", href: "/judicial/supreme-court", label: "Supreme Court" },
] as const;

export type JudicialPage = (typeof PAGES)[number]["id"];

export function JudicialNav({ current }: { current: JudicialPage }) {
  return (
    <nav aria-label="Judicial branch" className="flex flex-wrap gap-2">
      {PAGES.map((page) => (
        <Link
          key={page.id}
          href={page.href}
          aria-current={page.id === current ? "page" : undefined}
          className={`rounded-full border px-3.5 py-1.5 text-sm font-semibold transition-colors ${
            page.id === current
              ? "border-govnavy bg-govnavy text-white"
              : "border-line bg-panel text-ink-soft hover:border-govblue-400 hover:text-ink"
          }`}
        >
          {page.label}
        </Link>
      ))}
    </nav>
  );
}

/** A court by name, linked to its GovMap page when it is in the court list. */
export function CourtName({ court, fallback }: { court: CourtRef | null; fallback: string }) {
  if (!court) return <span>{fallback}</span>;
  return <Link className={linkClass} href={courtHref(court.code)}>{court.name}</Link>;
}

/** Judges with their most recent FJC service. */
export function JudgeTable({ judges, caption, showCourt = true }: {
  judges: JudgeListItem[];
  caption: string;
  showCourt?: boolean;
}) {
  return (
    <div className="overflow-x-auto rounded-2xl border border-line bg-panel shadow-card">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b border-line text-[11px] uppercase tracking-wider text-ink-muted">
          <tr>
            <th scope="col" className="px-4 py-3 font-semibold">Judge</th>
            {showCourt && <th scope="col" className="px-4 py-3 font-semibold">Court</th>}
            <th scope="col" className="px-4 py-3 font-semibold">Appointed by</th>
            <th scope="col" className="px-4 py-3 font-semibold">Commissioned</th>
            <th scope="col" className="px-4 py-3 font-semibold">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {judges.map((judge) => (
            <tr key={judge.nid}>
              <th scope="row" className="px-4 py-3 font-normal">
                <Link className={linkClass} href={judgeHref(judge.nid)}>{judge.name}</Link>
                {lifeYears(judge.birth_year, judge.death_year) && (
                  <span className="block text-xs text-ink-muted">{lifeYears(judge.birth_year, judge.death_year)}</span>
                )}
              </th>
              {showCourt && (
                <td className="px-4 py-3"><CourtName court={judge.court} fallback={judge.court_name} /></td>
              )}
              <td className="px-4 py-3">{judge.appointing_president ?? "Not recorded"}</td>
              <td className="px-4 py-3 tabular-nums">{judge.commission_date ? formatDate(judge.commission_date) : "Not recorded"}</td>
              <td className="px-4 py-3">{SERVICE_STATUS_LABELS[judge.status]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

type VacancyColumn = { label: string; value: (vacancy: Vacancy) => ReactNode };

const formatCount = (value: number | null) => (value === null ? null : value.toLocaleString());
const formatOptionalDate = (value: string | null) => (value ? formatDate(value) : null);

const VACANCY_COLUMNS: VacancyColumn[] = [
  { label: "Incumbent", value: (v) => v.incumbent },
  { label: "Reason", value: (v) => v.reason },
  { label: "Notice date", value: (v) => formatOptionalDate(v.notice_date) },
  { label: "Vacancy date", value: (v) => formatOptionalDate(v.opening_date) ?? v.opening_date_text },
  { label: "Nominee", value: (v) => v.nominee },
  { label: "Nominated", value: (v) => formatOptionalDate(v.nomination_date) },
  { label: "Confirmed", value: (v) => formatOptionalDate(v.confirmation_date) },
  { label: "Days pending", value: (v) => formatCount(v.days_pending) },
  { label: "Weighted filings", value: (v) => formatCount(v.weighted) },
  { label: "Adjusted filings", value: (v) => formatCount(v.adjusted) },
];

/**
 * One U.S. Courts listing as published. Each listing has its own columns, so
 * only columns with at least one value are shown.
 */
export function VacancyTable({ vacancies, caption }: { vacancies: Vacancy[]; caption: string }) {
  const columns = VACANCY_COLUMNS.filter((column) =>
    vacancies.some((vacancy) => {
      const value = column.value(vacancy);
      return value !== null && value !== undefined && value !== "";
    }),
  );
  return (
    <div className="overflow-x-auto rounded-2xl border border-line bg-panel shadow-card">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b border-line text-[11px] uppercase tracking-wider text-ink-muted">
          <tr>
            <th scope="col" className="px-4 py-3 font-semibold">Court</th>
            {columns.map((column) => (
              <th key={column.label} scope="col" className="px-4 py-3 font-semibold">{column.label}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {vacancies.map((vacancy) => (
            <tr key={`${vacancy.kind}-${vacancy.ordinal}`}>
              <th scope="row" className="px-4 py-3 font-normal">
                <CourtName court={vacancy.court} fallback={vacancy.court_index} />
                <span className="block text-xs text-ink-muted">
                  {[vacancy.court ? vacancy.court_index : null, vacancy.circuit ? `${vacancy.circuit} Circuit` : null]
                    .filter(Boolean).join(" · ")}
                </span>
              </th>
              {columns.map((column) => (
                <td key={column.label} className="px-4 py-3">{column.value(vacancy) ?? "—"}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** GovInfo case packages, newest first; each opens on GovInfo. */
export function OpinionItems({ packages }: { packages: CourtOpinion[] }) {
  return (
    <ol className="divide-y divide-line">
      {packages.map((item) => (
        <li key={item.package_id} className="py-3">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
            {item.case_number} · {item.court?.name ?? `Court code ${item.court_code}`}
          </p>
          <p className="mt-0.5">
            <SourceLink url={item.govinfo_url}>{item.title ?? item.package_id}</SourceLink>
          </p>
          <p className="mt-0.5 text-xs text-ink-soft">
            {item.date_issued ? `Issued ${formatDate(item.date_issued)}` : "Issue date not published"}
          </p>
        </li>
      ))}
    </ol>
  );
}

/**
 * A bar per day, drawn with CSS boxes like WeeklyBars. Decorative: pair it
 * with ChartFigure, whose table holds the exact numbers.
 */
export function DailyBars({ days }: { days: { day: string; count: number }[] }) {
  const scale = niceScale(Math.max(0, ...days.map((entry) => entry.count)));
  const labels = labeledIndexes(days.length);
  return (
    <div aria-hidden="true" className="select-none">
      <div className="flex gap-2">
        <div className="relative h-40 w-8 shrink-0 text-[10px] tabular-nums text-ink-muted">
          {scale.ticks.map((tick) => (
            <span
              key={tick}
              className="absolute right-0 translate-y-1/2 leading-none"
              style={{ bottom: `${percentOf(tick, scale.max)}%` }}
            >
              {tick.toLocaleString("en-US")}
            </span>
          ))}
        </div>
        <div className="relative h-40 min-w-0 flex-1">
          {scale.ticks.map((tick) => (
            <div
              key={tick}
              className={`absolute inset-x-0 border-t ${tick === 0 ? "border-ink-muted/60" : "border-line"}`}
              style={{ bottom: `${percentOf(tick, scale.max)}%` }}
            />
          ))}
          <div className="absolute inset-0 flex items-end gap-px sm:gap-0.5">
            {days.map((entry) => (
              <div
                key={entry.day}
                title={`${formatWeek(entry.day)}: ${entry.count.toLocaleString("en-US")}`}
                className="flex h-full min-w-0 flex-1 items-end rounded-sm transition-colors hover:bg-sunken/70"
              >
                {entry.count > 0 && (
                  <div
                    className="w-full rounded-t-sm bg-govblue-600"
                    style={{ height: `${percentOf(entry.count, scale.max)}%`, minHeight: 2 }}
                  />
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="ml-10 mt-1.5 flex gap-px text-[10px] text-ink-muted sm:gap-0.5">
        {days.map((entry, index) => (
          <span key={entry.day} className="flex min-w-0 flex-1 justify-center whitespace-nowrap">
            {labels.has(index) ? formatWeek(entry.day) : ""}
          </span>
        ))}
      </div>
    </div>
  );
}
