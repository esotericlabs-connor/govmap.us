import Link from "next/link";
import { notFound } from "next/navigation";

import { DataState } from "@/components/dashboard/DataState";
import { Panel, PanelLink } from "@/components/dashboard/Panel";
import { DocumentItems, ExecutiveNav, Fact, linkClass, SourceLink } from "@/components/ExecutiveKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet, HttpError } from "@/lib/api";
import {
  BRANCH_LABELS,
  fiscalPeriodMonth,
  fiscalYearCoverage,
  formatMoneyScaled,
} from "@/lib/executive.mjs";
import type { AgencyDetail } from "@/lib/executive-types";
import { formatMoneyExact, maxPositiveMoney, moneyPercent } from "@/lib/money.mjs";

export const dynamic = "force-dynamic";

type Params = Promise<{ code: string }>;

async function load(code: string): Promise<AgencyDetail | "missing" | null> {
  try {
    return await apiGet<AgencyDetail>(`/api/executive/agencies/${encodeURIComponent(code)}`);
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) return "missing";
    console.error("Executive agency could not be loaded", error);
    return null;
  }
}

export async function generateMetadata({ params }: { params: Params }) {
  const { code } = await params;
  const agency = /^\d{3,4}$/.test(code) ? await load(code) : "missing";
  return { title: agency && agency !== "missing" ? agency.name : "Federal agency" };
}

function BudgetYears({ agency }: { agency: AgencyDetail }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <caption className="sr-only">Budget by fiscal year</caption>
        <thead className="border-b border-line text-[11px] uppercase tracking-wider text-ink-muted">
          <tr>
            <th scope="col" className="py-2 pr-4 font-semibold">Fiscal year</th>
            <th scope="col" className="py-2 pr-4 text-right font-semibold">Budgetary resources</th>
            <th scope="col" className="py-2 pr-4 text-right font-semibold">Obligated</th>
            <th scope="col" className="py-2 pr-4 text-right font-semibold">Outlays</th>
            <th scope="col" className="py-2 text-right font-semibold">Share of federal resources</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {agency.budget_years.map((year) => (
            <tr key={year.fiscal_year}>
              <th scope="row" className="py-2 pr-4 font-normal">
                {fiscalYearCoverage(year.fiscal_year, year.latest_period)}
              </th>
              <td className="py-2 pr-4 text-right tabular-nums" title={formatMoneyExact(year.budgetary_resources)}>
                {formatMoneyScaled(year.budgetary_resources)}
              </td>
              <td className="py-2 pr-4 text-right tabular-nums" title={formatMoneyExact(year.obligated)}>
                {formatMoneyScaled(year.obligated)}
              </td>
              <td className="py-2 pr-4 text-right tabular-nums" title={formatMoneyExact(year.outlayed)}>
                {formatMoneyScaled(year.outlayed)}
              </td>
              <td className="py-2 text-right tabular-nums">
                {year.budgetary_resources !== null && year.government_budgetary_resources !== null
                  ? `${moneyPercent(year.budgetary_resources, year.government_budgetary_resources).toFixed(2)}%`
                  : "Not reported"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ObligationPeriods({ agency }: { agency: AgencyDetail }) {
  const fiscalYear = agency.periods_fiscal_year;
  if (fiscalYear === null || agency.periods.length === 0) return null;
  const maximum = maxPositiveMoney(agency.periods.map((row) => row.cumulative_obligated));
  return (
    <Panel level={2} title={`Obligations through FY ${fiscalYear}`} eyebrow="Cumulative by reporting period">
      <ol className="space-y-1.5 text-sm">
        {agency.periods.map((row) => (
          <li key={row.period} className="grid grid-cols-[9rem_1fr_7rem] items-center gap-3">
            <span className="text-ink-soft">{fiscalPeriodMonth(fiscalYear, row.period)}</span>
            <span className="h-2.5 rounded-full bg-sunken" aria-hidden="true">
              <span
                className="block h-full rounded-full bg-govblue-600"
                style={{ width: `${moneyPercent(row.cumulative_obligated, maximum)}%` }}
              />
            </span>
            <span className="text-right tabular-nums" title={formatMoneyExact(row.cumulative_obligated)}>
              {formatMoneyScaled(row.cumulative_obligated)}
            </span>
          </li>
        ))}
      </ol>
      <p className="mt-3 text-xs text-ink-muted">
        Each figure is the running total for the fiscal year so far, so the periods are not added together.
      </p>
    </Panel>
  );
}

function Subcomponents({ agency }: { agency: AgencyDetail }) {
  if (agency.subcomponent_fiscal_year === null || agency.subcomponents.length === 0) return null;
  return (
    <Panel level={2} title={`Budget by component, FY ${agency.subcomponent_fiscal_year}`} eyebrow="USAspending">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[36rem] text-left text-sm">
          <caption className="sr-only">Budget by agency component</caption>
          <thead className="border-b border-line text-[11px] uppercase tracking-wider text-ink-muted">
            <tr>
              <th scope="col" className="py-2 pr-4 font-semibold">Component</th>
              <th scope="col" className="py-2 pr-4 text-right font-semibold">Budgetary resources</th>
              <th scope="col" className="py-2 pr-4 text-right font-semibold">Obligations</th>
              <th scope="col" className="py-2 text-right font-semibold">Outlays</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {agency.subcomponents.map((row) => (
              <tr key={row.slug}>
                <th scope="row" className="py-2 pr-4 font-normal">{row.name}</th>
                <td className="py-2 pr-4 text-right tabular-nums">{formatMoneyScaled(row.budgetary_resources)}</td>
                <td className="py-2 pr-4 text-right tabular-nums">{formatMoneyScaled(row.obligations)}</td>
                <td className="py-2 text-right tabular-nums">{formatMoneyScaled(row.outlays)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function FederalRegister({ agency }: { agency: AgencyDetail }) {
  const fr = agency.federal_register_agency;
  if (!fr) {
    return (
      <DataState kind="missing" title="No Federal Register agency is linked">
        This agency has not been matched to a Federal Register agency in GovMap&rsquo;s reviewed
        crosswalk, so its documents are not listed here. They can still be found by searching{" "}
        <Link className={linkClass} href="/executive/documents">all documents</Link>.
      </DataState>
    );
  }
  return (
    <Panel
      level={2}
      title="Federal Register"
      eyebrow="Recent documents"
      action={<PanelLink href={`/executive/documents?agency_id=${fr.id}`}>All documents</PanelLink>}
    >
      <p className="text-sm text-ink-soft">
        Published as <SourceLink url={fr.url}>{fr.name}</SourceLink>
        {agency.federal_register_link_note ? `. ${agency.federal_register_link_note}` : ""}
      </p>
      {agency.federal_register_children.length > 0 && (
        <p className="mt-2 text-sm text-ink-soft">
          Sub-agencies:{" "}
          {agency.federal_register_children.map((child, index) => (
            <span key={child.id}>
              {index > 0 && ", "}
              <Link className={linkClass} href={`/executive/documents?agency_id=${child.id}`}>{child.name}</Link>
            </span>
          ))}
        </p>
      )}
      {agency.recent_documents.length > 0 ? (
        <div className="mt-3">
          <DocumentItems documents={agency.recent_documents} />
        </div>
      ) : (
        <p className="mt-3 text-sm text-ink-muted">No documents from this agency are on file.</p>
      )}
    </Panel>
  );
}

export default async function AgencyPage({ params }: { params: Params }) {
  const { code } = await params;
  if (!/^\d{3,4}$/.test(code)) notFound();
  const agency = await load(code);
  if (agency === "missing") notFound();

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow={agency ? BRANCH_LABELS[agency.branch] : "Federal agency"} title={agency?.name ?? "Federal agency"}>
        {agency?.abbreviation ? `${agency.abbreviation} · ` : ""}USAspending top-tier agency {code}
      </PageBanner>
      <div className="mx-auto max-w-6xl space-y-7 px-6 pt-8">
        <ExecutiveNav current="overview" />
        <Link className={linkClass} href="/executive">← All agencies</Link>
        {!agency ? (
          <DataState kind="error" title="This agency could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <>
            <Panel level={2} title="About this agency" eyebrow="USAspending profile">
              {agency.mission && <p className="text-sm leading-relaxed text-ink">{agency.mission}</p>}
              <dl className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <Fact label="Branch">
                  {BRANCH_LABELS[agency.branch]}
                  {agency.branch_note ? ` — ${agency.branch_note}` : ""}
                </Fact>
                <Fact label="Sub-tier agencies">{agency.subtier_agency_count?.toLocaleString()}</Fact>
                <Fact label="Website">{agency.website && <SourceLink url={agency.website}>{agency.website}</SourceLink>}</Fact>
                <Fact label="Budget justification">
                  {agency.congressional_justification_url && (
                    <SourceLink url={agency.congressional_justification_url}>Congressional justification</SourceLink>
                  )}
                </Fact>
                <Fact label="Source">
                  {agency.usaspending_url && <SourceLink url={agency.usaspending_url}>USAspending agency profile</SourceLink>}
                </Fact>
              </dl>
            </Panel>

            {agency.budget_years.length > 0 ? (
              <Panel level={2} title="Budget by fiscal year" eyebrow="Budgetary resources, obligations and outlays">
                <BudgetYears agency={agency} />
              </Panel>
            ) : (
              <DataState kind="missing" title="No budget years have been reported for this agency" />
            )}
            <ObligationPeriods agency={agency} />
            <Subcomponents agency={agency} />
            <FederalRegister agency={agency} />
          </>
        )}
      </div>
    </main>
  );
}
