import Link from "next/link";

import { DataState } from "@/components/dashboard/DataState";
import { Panel } from "@/components/dashboard/Panel";
import { formatDate } from "@/components/DetailKit";
import { FilterForm, linkClass, SelectField, SourceLink } from "@/components/ExecutiveKit";
import { JudgeTable, JudicialNav } from "@/components/JudicialKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet, HttpError } from "@/lib/api";
import { readExecutiveQuery } from "@/lib/executive.mjs";
import { TERM_QUERY, termLabel } from "@/lib/judicial.mjs";
import type { JudgeList, SupremeCourtList, SupremeCourtOpinion } from "@/lib/judicial-types";

export const dynamic = "force-dynamic";
export const metadata = {
  title: "Supreme Court",
  description: "Supreme Court slip opinions by term, linked to the Court's own PDFs, and the sitting Justices.",
};

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

const PATH = "/judicial/supreme-court";

async function loadOpinions(term: string): Promise<SupremeCourtList | "unavailable-term" | null> {
  try {
    return await apiGet<SupremeCourtList>(`/api/judicial/supreme-court${term ? `?term=${term}` : ""}`);
  } catch (error) {
    // The only 404 here is a term with no slip opinions loaded.
    if (error instanceof HttpError && error.status === 404) return "unavailable-term";
    console.error("Supreme Court opinions could not be loaded", error);
    return null;
  }
}

async function loadJustices(): Promise<JudgeList | null> {
  try {
    return await apiGet<JudgeList>("/api/judicial/judges?supreme_court=true&status=active&limit=25");
  } catch (error) {
    console.error("Supreme Court justices could not be loaded", error);
    return null;
  }
}

function OpinionRow({ opinion }: { opinion: SupremeCourtOpinion }) {
  return (
    <li className="py-3">
      <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
        {[`No. ${opinion.docket}`, opinion.citation, opinion.author_code ? `Opinion by ${opinion.author_code}` : null]
          .filter(Boolean).join(" · ")}
      </p>
      <p className="mt-0.5">
        <SourceLink url={opinion.pdf_url}>{opinion.case_name}</SourceLink>
      </p>
      <p className="mt-0.5 text-xs text-ink-soft">Decided {formatDate(opinion.decided)}</p>
      {opinion.holding && (
        <p className="mt-1 text-sm text-ink">
          <span className="font-semibold">As published by the Court: </span>
          {opinion.holding}
        </p>
      )}
    </li>
  );
}

export default async function SupremeCourtPage({ searchParams }: { searchParams: SearchParams }) {
  const { filters, invalid } = readExecutiveQuery(await searchParams, TERM_QUERY);
  const [response, justices] = await Promise.all([
    invalid ? Promise.resolve(null) : loadOpinions(filters.term),
    loadJustices(),
  ]);
  const unavailableTerm = response === "unavailable-term";
  const list = response === "unavailable-term" ? null : response;

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Judicial branch" title="Supreme Court of the United States">
        Slip opinions as the Court releases them, each linked to the Court&rsquo;s own copy, and the
        Justices now serving.
      </PageBanner>

      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <JudicialNav current="supreme-court" />

        {list?.loaded && list.terms.length > 1 && (
          <Panel level={2} title="Choose a term" eyebrow="Slip opinions">
            <FilterForm action={PATH} label="Choose a term" clear={false}>
              <SelectField
                name="term"
                label="Term"
                value={filters.term || String(list.term ?? "")}
                options={list.terms.map((term) => ({ value: String(term), label: termLabel(term) }))}
              />
            </FilterForm>
          </Panel>
        )}

        {invalid ? (
          <DataState kind="error" title="This term is invalid">
            Choose a term between 2000 and 2100. <Link className={linkClass} href={PATH}>Latest term</Link>
          </DataState>
        ) : unavailableTerm ? (
          <DataState kind="missing" title={`No slip opinions are loaded for ${termLabel(Number(filters.term))}`}>
            <Link className={linkClass} href={PATH}>Show the latest term</Link>
          </DataState>
        ) : !list ? (
          <DataState kind="error" title="Slip opinions could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : !list.loaded || list.term === null ? (
          <DataState kind="missing" title="Slip opinions have not been loaded yet">
            Check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <section aria-label={`Slip opinions, ${termLabel(list.term)}`} className="space-y-3">
            <p role="status" className="text-sm text-ink-muted">
              {list.opinions.length.toLocaleString()} slip opinion{list.opinions.length === 1 ? "" : "s"} in{" "}
              {termLabel(list.term)} · most recent first
            </p>
            {list.opinions.length === 0 ? (
              <DataState kind="empty" title="No slip opinions have been released this term yet." />
            ) : (
              <ol className="divide-y divide-line rounded-2xl border border-line bg-panel px-5 shadow-card">
                {list.opinions.map((opinion) => (
                  <OpinionRow key={`${opinion.term}-${opinion.r_number}`} opinion={opinion} />
                ))}
              </ol>
            )}
          </section>
        )}

        <Panel level={2} title="Sitting Justices" eyebrow="Federal Judicial Center">
          {!justices ? (
            <p className="text-sm text-ink-soft">The Justices could not load. Please try again.</p>
          ) : !justices.loaded ? (
            <p className="text-sm text-ink-soft">The FJC directory has not been loaded yet.</p>
          ) : justices.judges.length === 0 ? (
            <p className="text-sm text-ink-soft">The FJC directory lists no sitting Justices.</p>
          ) : (
            <JudgeTable judges={justices.judges} caption="Sitting Justices of the Supreme Court" showCourt={false} />
          )}
        </Panel>

        <DataState kind="partial" title="About slip opinions">
          A slip opinion is the Court&rsquo;s first published version of a decision; the official text is
          the later bound volume of the United States Reports. The author code and the text after a case
          name are as the Court publishes them; GovMap does not summarize opinions.
        </DataState>
      </div>
    </main>
  );
}
