import Link from "next/link";

import { DataState, FreshnessBadge } from "@/components/dashboard/DataState";
import { Metric, Panel } from "@/components/dashboard/Panel";
import { formatDate } from "@/components/DetailKit";
import { linkClass } from "@/components/ExecutiveKit";
import { JUDICIAL_SOURCE_LABELS, JudicialNav } from "@/components/JudicialKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet } from "@/lib/api";
import { ordinal } from "@/lib/bill-progress.mjs";
import { classifyFreshness, describeCadence, formatAge, parseFreshnessReferenceTime } from "@/lib/freshness.mjs";
import { termLabel, VACANCY_KIND_LABELS } from "@/lib/judicial.mjs";
import type { FacetCount } from "@/lib/executive-types";
import type { JudicialOverview } from "@/lib/judicial-types";

// Rendered on demand — the backend isn't reachable during the image build.
export const dynamic = "force-dynamic";
export const metadata = {
  title: "Judicial branch",
  description:
    "Federal judges from the FJC, judicial vacancies from U.S. Courts, judicial nominations, court opinions from GovInfo and Supreme Court slip opinions.",
};

const countOf = (facets: FacetCount[], value: string) =>
  facets.find((facet) => facet.value === value)?.count ?? 0;

async function load(): Promise<{ overview: JudicialOverview; nowMs: number } | null> {
  try {
    const overview = await apiGet<JudicialOverview>("/api/judicial/overview");
    return { overview, nowMs: parseFreshnessReferenceTime(overview.generated_at) };
  } catch (error) {
    console.error("Judicial overview could not be loaded", error);
    return null;
  }
}

function Summary({ overview }: { overview: JudicialOverview }) {
  const active = countOf(overview.sitting_by_status, "active");
  const senior = countOf(overview.sitting_by_status, "senior");
  const current = overview.vacancy_reports.find((report) => report.kind === "current");
  const nominations = overview.nominations_by_status.reduce((total, facet) => total + facet.count, 0);
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Metric
        label="Sitting Article III judges"
        value={overview.judges_loaded ? (active + senior).toLocaleString() : "Not loaded"}
        detail={overview.judges_loaded
          ? `${active.toLocaleString()} active · ${senior.toLocaleString()} on senior status`
          : "FJC directory not loaded yet"}
        href="/judicial/judges"
      />
      <Metric
        label="Current vacancies"
        value={current ? current.published_total.toLocaleString() : "Not loaded"}
        detail={current
          ? `As of ${formatDate(current.as_of)}${current.stale ? " · listing is out of date" : ""}`
          : "U.S. Courts listing not loaded yet"}
        href="/judicial/vacancies"
      />
      <Metric
        label={`Judicial nominations, ${ordinal(overview.nominations_congress)} Congress`}
        value={nominations.toLocaleString()}
        detail={`${countOf(overview.nominations_by_status, "confirmed").toLocaleString()} confirmed`}
        href="/judicial/nominations"
      />
      <Metric
        label="Court opinion packages"
        value={overview.opinion_packages.toLocaleString()}
        detail={overview.opinions_checkpoint
          ? `GovInfo, checked through ${formatDate(overview.opinions_checkpoint)}`
          : "GovInfo not loaded yet"}
        href="/judicial/opinions"
      />
    </div>
  );
}

function VacancyReports({ overview }: { overview: JudicialOverview }) {
  if (overview.vacancy_reports.length === 0) return null;
  return (
    <Panel level={2} title="U.S. Courts vacancy listings" eyebrow="As published">
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {overview.vacancy_reports.map((report) => (
          <li key={report.kind} className="rounded-xl border border-line p-4">
            <Link className={linkClass} href={`/judicial/vacancies?kind=${report.kind}`}>
              {VACANCY_KIND_LABELS[report.kind]}
            </Link>
            <p className="mt-1 font-display text-2xl font-bold tabular-nums text-ink">
              {report.published_total.toLocaleString()}
            </p>
            <p className="text-xs text-ink-soft">
              As of {formatDate(report.as_of)}
              {report.stale && <span className="font-semibold text-ink"> · out of date</span>}
            </p>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-ink-muted">
        A listing is marked out of date when U.S. Courts has not published a new one in 45 days.
        Future vacancies are announced departures; those seats are still filled.
      </p>
    </Panel>
  );
}

function Sources({ overview, nowMs }: { overview: JudicialOverview; nowMs: number }) {
  return (
    <Panel level={2} title="Sources and freshness" eyebrow="Transparency">
      <ul className="divide-y divide-line text-sm">
        {overview.sources.map((source) => (
          <li key={source.source} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5">
            <span className="font-semibold text-ink">
              {JUDICIAL_SOURCE_LABELS[source.source] ?? source.source}
              <span className="ml-2 font-normal text-ink-muted">{describeCadence(source.source)}</span>
            </span>
            <FreshnessBadge state={classifyFreshness(source.source, source.last_success, nowMs)}>
              {source.last_success ? formatAge(source.last_success, nowMs) : null}
            </FreshnessBadge>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-ink-soft">
        Each judge is one Federal Judicial Center record, linked to courts and nominations only through
        reviewed mappings, never by matching names.{" "}
        <Link className={linkClass} href="/status">Data pipeline status</Link>
      </p>
    </Panel>
  );
}

export default async function JudicialPage() {
  const summary = await load();

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Judicial branch" title="The federal courts">
        Article III judges and their service, the vacancies U.S. Courts reports, judicial nominations
        before the Senate, and opinions published by the courts and the Supreme Court.
      </PageBanner>

      <div className="mx-auto max-w-6xl space-y-7 px-6 pt-8">
        <JudicialNav current="overview" />

        {!summary ? (
          <DataState kind="error" title="The Judicial summary could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <>
            <Summary overview={summary.overview} />

            {summary.overview.unlinked_sitting_services > 0 && (
              <DataState kind="partial" title="Some sitting judges are not linked to a court">
                {summary.overview.unlinked_sitting_services.toLocaleString()} sitting service
                {summary.overview.unlinked_sitting_services === 1 ? " record names" : " records name"} a
                court GovMap&rsquo;s reviewed court list does not cover yet. Those judges are still listed,
                but court pages and counts leave them out until the list is reviewed.
              </DataState>
            )}

            <VacancyReports overview={summary.overview} />

            <Panel level={2} title="Supreme Court" eyebrow="Slip opinions">
              {summary.overview.supreme_court_term === null ? (
                <p className="text-sm text-ink-soft">No slip opinions have been loaded yet.</p>
              ) : (
                <p className="text-sm text-ink-soft">
                  {summary.overview.supreme_court_opinions.toLocaleString()} slip opinion
                  {summary.overview.supreme_court_opinions === 1 ? "" : "s"} released in{" "}
                  {termLabel(summary.overview.supreme_court_term)}.{" "}
                  <Link className={linkClass} href="/judicial/supreme-court">Read the opinions</Link>
                </p>
              )}
            </Panel>
          </>
        )}

        <DataState kind="planned" title="Not covered yet">
          Authorized judgeships per court, magistrate and bankruptcy judges, territorial court judges and
          the full text of lower-court opinions are not published in a form GovMap can load with stable
          identifiers, so they are left out rather than estimated.
        </DataState>

        {summary && <Sources overview={summary.overview} nowMs={summary.nowMs} />}
      </div>
    </main>
  );
}
