import Link from "next/link";

import { DataState } from "@/components/dashboard/DataState";
import { Panel } from "@/components/dashboard/Panel";
import { FilterForm, linkClass, SelectField } from "@/components/ExecutiveKit";
import { JudicialNav } from "@/components/JudicialKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet } from "@/lib/api";
import { hasExecutiveFilters, readExecutiveQuery } from "@/lib/executive.mjs";
import { COURT_KIND_LABELS, COURT_QUERY, courtHref } from "@/lib/judicial.mjs";
import type { CourtKind, CourtList, CourtListItem } from "@/lib/judicial-types";

export const dynamic = "force-dynamic";
export const metadata = {
  title: "Federal courts",
  description: "The federal courts with their sitting judges, reported vacancies and published opinions.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

const PATH = "/judicial/courts";

async function load(kind: string): Promise<CourtList | null> {
  try {
    return await apiGet<CourtList>(`/api/judicial/courts${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`);
  } catch (error) {
    console.error("Courts could not be loaded", error);
    return null;
  }
}

function CourtTable({ kind, courts, list }: { kind: CourtKind; courts: CourtListItem[]; list: CourtList }) {
  const judges = kind !== "bankruptcy";
  return (
    <Panel level={2} title={COURT_KIND_LABELS[kind]} eyebrow={`${courts.length.toLocaleString()} courts`}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] text-left text-sm">
          <caption className="sr-only">{COURT_KIND_LABELS[kind]}</caption>
          <thead className="border-b border-line text-[11px] uppercase tracking-wider text-ink-muted">
            <tr>
              <th scope="col" className="py-2 pr-4 font-semibold">Court</th>
              {judges && <th scope="col" className="py-2 pr-4 text-right font-semibold">Active judges</th>}
              {judges && <th scope="col" className="py-2 pr-4 text-right font-semibold">Senior judges</th>}
              {judges && <th scope="col" className="py-2 pr-4 text-right font-semibold">Vacancies</th>}
              <th scope="col" className="py-2 text-right font-semibold">Opinion packages</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {courts.map((court) => (
              <tr key={court.code}>
                <th scope="row" className="py-2 pr-4 font-normal">
                  <Link className={linkClass} href={courtHref(court.code)}>{court.name}</Link>
                  <span className="block text-xs text-ink-muted">
                    {[
                      court.kind === "national" ? null : `${court.circuit} Circuit`,
                      court.territorial ? "Territorial court" : null,
                      court.emergencies > 0 ? `${court.emergencies.toLocaleString()} judicial emergenc${court.emergencies === 1 ? "y" : "ies"}` : null,
                    ].filter(Boolean).join(" · ")}
                  </span>
                </th>
                {judges && (
                  <td className="py-2 pr-4 text-right tabular-nums">
                    {list.judges_loaded ? court.active_judges.toLocaleString() : "—"}
                  </td>
                )}
                {judges && (
                  <td className="py-2 pr-4 text-right tabular-nums">
                    {list.judges_loaded ? court.senior_judges.toLocaleString() : "—"}
                  </td>
                )}
                {judges && (
                  <td className="py-2 pr-4 text-right tabular-nums">
                    {list.vacancies_loaded ? court.current_vacancies.toLocaleString() : "—"}
                    {list.vacancies_loaded && court.future_vacancies > 0 && (
                      <span className="block text-xs text-ink-muted">+{court.future_vacancies.toLocaleString()} future</span>
                    )}
                  </td>
                )}
                <td className="py-2 text-right tabular-nums">
                  {list.opinions_loaded ? court.opinion_packages.toLocaleString() : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

export default async function CourtsPage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, invalid } = readExecutiveQuery(await searchParams, COURT_QUERY);
  const list = invalid ? null : await load(filters.kind);
  const groups = (Object.keys(COURT_KIND_LABELS) as CourtKind[])
    .map((kind) => ({ kind, courts: list?.courts.filter((court) => court.kind === kind) ?? [] }))
    .filter((group) => group.courts.length > 0);
  const missing = list
    ? [
        list.judges_loaded ? null : "judges",
        list.vacancies_loaded ? null : "vacancies",
        list.opinions_loaded ? null : "opinions",
      ].filter((name): name is string => name !== null)
    : [];

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Judicial branch" title="Federal courts">
        The courts of appeals, district courts, bankruptcy courts and national courts, with their sitting
        judges, the vacancies U.S. Courts reports and the opinions published on GovInfo.
      </PageBanner>

      <div className="mx-auto max-w-6xl space-y-7 px-6 pt-8">
        <JudicialNav current="courts" />

        <Panel level={2} title="Filter courts" eyebrow="Court list">
          <FilterForm action={PATH} label="Filter courts" clear={hasExecutiveFilters(filters)}>
            <SelectField
              name="kind"
              label="Kind of court"
              value={filters.kind}
              options={[
                { value: "", label: "All courts" },
                ...Object.entries(COURT_KIND_LABELS).map(([value, label]) => ({ value, label })),
              ]}
            />
          </FilterForm>
        </Panel>

        {invalid ? (
          <DataState kind="error" title="This filter is invalid">
            Choose a listed kind of court. <Link className={linkClass} href={PATH}>Clear filters</Link>
          </DataState>
        ) : !list ? (
          <DataState kind="error" title="Courts could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <>
            {missing.length > 0 && (
              <DataState kind="missing" title={`Not loaded yet: ${missing.join(", ")}`}>
                Those columns show a dash until their source loads; a dash does not mean zero. Check the{" "}
                <Link className={linkClass} href="/status">data pipeline status</Link>.
              </DataState>
            )}
            {groups.map((group) => (
              <CourtTable key={group.kind} kind={group.kind} courts={group.courts} list={list} />
            ))}
          </>
        )}

        <DataState kind="partial" title="How to read these counts">
          Judges are counted on the court of each sitting service the FJC records. Vacancies are the
          current U.S. Courts listing; future vacancies are announced departures from seats that are still
          filled. Bankruptcy judges are not Article III judges, so bankruptcy courts list opinions only.
          Territorial courts have no judges in the FJC directory.
        </DataState>
      </div>
    </main>
  );
}
