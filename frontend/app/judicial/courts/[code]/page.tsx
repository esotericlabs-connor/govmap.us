import Link from "next/link";
import { notFound } from "next/navigation";

import { DataState } from "@/components/dashboard/DataState";
import { Panel, PanelLink } from "@/components/dashboard/Panel";
import { linkClass } from "@/components/ExecutiveKit";
import { JudgeTable, JudicialNav, OpinionItems, VacancyTable } from "@/components/JudicialKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet, HttpError } from "@/lib/api";
import { COURT_KIND_LABELS, isCourtCode, VACANCY_KIND_LABELS } from "@/lib/judicial.mjs";
import type { CourtDetail, VacancyKind } from "@/lib/judicial-types";

export const dynamic = "force-dynamic";

type Params = Promise<{ code: string }>;

async function load(code: string): Promise<CourtDetail | "missing" | null> {
  try {
    return await apiGet<CourtDetail>(`/api/judicial/courts/${encodeURIComponent(code)}`);
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) return "missing";
    console.error("Court could not be loaded", error);
    return null;
  }
}

export async function generateMetadata({ params }: { params: Params }) {
  const { code } = await params;
  const court = isCourtCode(code) ? await load(code) : "missing";
  return { title: court && court !== "missing" ? court.court.name : "Federal court" };
}

function Judges({ detail }: { detail: CourtDetail }) {
  const { court } = detail;
  if (court.kind === "bankruptcy") return null;
  return (
    <Panel
      level={2}
      title="Sitting judges"
      eyebrow="Federal Judicial Center"
      action={<PanelLink href={`/judicial/judges?court=${encodeURIComponent(court.code)}`}>Search this court</PanelLink>}
    >
      {detail.territorial ? (
        <p className="text-sm text-ink-soft">
          This is a territorial court. Its judges serve fixed terms and are not in the FJC&rsquo;s directory
          of Article III judges, so none are listed.
        </p>
      ) : !detail.judges_loaded ? (
        <p className="text-sm text-ink-soft">The FJC directory has not been loaded yet.</p>
      ) : detail.judges.length === 0 ? (
        <p className="text-sm text-ink-soft">The FJC directory lists no sitting judges on this court.</p>
      ) : (
        <JudgeTable judges={detail.judges} caption={`Sitting judges of the ${court.name}`} showCourt={false} />
      )}
    </Panel>
  );
}

function Vacancies({ detail }: { detail: CourtDetail }) {
  if (detail.vacancies.length === 0) return null;
  const kinds = (Object.keys(VACANCY_KIND_LABELS) as VacancyKind[])
    .map((kind) => ({ kind, rows: detail.vacancies.filter((vacancy) => vacancy.kind === kind) }))
    .filter((group) => group.rows.length > 0);
  return (
    <Panel level={2} title="Vacancies" eyebrow="U.S. Courts">
      <div className="space-y-5">
        {kinds.map((group) => (
          <section key={group.kind} className="space-y-2">
            <h3 className="font-display text-sm font-bold text-ink">
              <Link className={linkClass} href={`/judicial/vacancies?kind=${group.kind}`}>{VACANCY_KIND_LABELS[group.kind]}</Link>
            </h3>
            <VacancyTable vacancies={group.rows} caption={`${VACANCY_KIND_LABELS[group.kind]} on the ${detail.court.name}`} />
          </section>
        ))}
      </div>
    </Panel>
  );
}

export default async function CourtPage({ params }: { params: Params }) {
  const { code } = await params;
  if (!isCourtCode(code)) notFound();
  const detail = await load(code);
  if (detail === "missing") notFound();

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow={detail ? COURT_KIND_LABELS[detail.court.kind] : "Federal court"} title={detail?.court.name ?? "Federal court"}>
        {detail && detail.court.kind !== "national" ? `${detail.court.circuit} Circuit · ` : ""}GovInfo court code {code}
      </PageBanner>
      <div className="mx-auto max-w-6xl space-y-7 px-6 pt-8">
        <JudicialNav current="courts" />
        <Link className={linkClass} href="/judicial/courts">← All courts</Link>
        {!detail ? (
          <DataState kind="error" title="This court could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <>
            <Judges detail={detail} />
            <Vacancies detail={detail} />
            <Panel
              level={2}
              title="Recent opinions"
              eyebrow="GovInfo"
              action={<PanelLink href={`/judicial/opinions?court=${encodeURIComponent(detail.court.code)}`}>All opinions</PanelLink>}
            >
              {detail.recent_opinions.length > 0 ? (
                <OpinionItems packages={detail.recent_opinions} />
              ) : (
                <p className="text-sm text-ink-soft">
                  No opinions from this court are on file. GovMap keeps a rolling window of recent GovInfo
                  publications, and not every court publishes there.
                </p>
              )}
            </Panel>
          </>
        )}
      </div>
    </main>
  );
}
