import Link from "next/link";
import { notFound } from "next/navigation";

import { DataState } from "@/components/dashboard/DataState";
import { Panel } from "@/components/dashboard/Panel";
import { formatDate } from "@/components/DetailKit";
import { ExecutiveNav, Fact, linkClass, SourceLink } from "@/components/ExecutiveKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet, HttpError } from "@/lib/api";
import { ordinal } from "@/lib/bill-progress.mjs";
import { NOMINATION_STATUS_LABELS } from "@/lib/executive.mjs";
import type { NominationDetail } from "@/lib/executive-types";

export const dynamic = "force-dynamic";

type Params = Promise<{ congress: string; citation: string }>;

const CITATION = /^PN\d{1,5}(-\d{1,3})?$/;

function parseParams(congress: string, citation: string): { congress: number; citation: string } | null {
  if (!/^\d{1,3}$/.test(congress) || !CITATION.test(citation)) return null;
  const number = Number(congress);
  return number >= 1 && number <= 200 ? { congress: number, citation } : null;
}

async function load(congress: number, citation: string): Promise<NominationDetail | "missing" | null> {
  try {
    return await apiGet<NominationDetail>(
      `/api/executive/nominations/${congress}/${encodeURIComponent(citation)}`,
    );
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) return "missing";
    console.error("Nomination could not be loaded", error);
    return null;
  }
}

export async function generateMetadata({ params }: { params: Params }) {
  const raw = await params;
  const parsed = parseParams(raw.congress, raw.citation);
  return { title: parsed ? `Nomination ${parsed.citation}, ${ordinal(parsed.congress)} Congress` : "Nomination" };
}

function yesNo(value: boolean | null): string | null {
  return value === null ? null : value ? "Yes" : "No";
}

export default async function NominationPage({ params }: { params: Params }) {
  const raw = await params;
  const parsed = parseParams(raw.congress, raw.citation);
  if (!parsed) notFound();
  const nomination = await load(parsed.congress, parsed.citation);
  if (nomination === "missing") notFound();

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner
        eyebrow={`Nomination ${parsed.citation} · ${ordinal(parsed.congress)} Congress`}
        title={nomination?.description ?? `Nomination ${parsed.citation}`}
      >
        {nomination
          ? `${NOMINATION_STATUS_LABELS[nomination.status]}${nomination.organization ? ` · ${nomination.organization}` : ""}`
          : "Senate nomination"}
      </PageBanner>
      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <ExecutiveNav current="nominations" />
        <Link className={linkClass} href="/executive/nominations">← All nominations</Link>
        {!nomination ? (
          <DataState kind="error" title="This nomination could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <>
            <Panel level={2} title="Nomination details" eyebrow="Congress.gov">
              <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <Fact label="Status">{NOMINATION_STATUS_LABELS[nomination.status]}</Fact>
                <Fact label="Received">{formatDate(nomination.received_date)}</Fact>
                <Fact label="Latest action">{formatDate(nomination.latest_action_date)}</Fact>
                <Fact label="Organization">{nomination.organization}</Fact>
                <Fact label="Nominees">{nomination.nominee_count.toLocaleString()}</Fact>
                <Fact label="Executive Calendar number">{nomination.executive_calendar_number}</Fact>
                <Fact label="Privileged nomination">{yesNo(nomination.is_privileged)}</Fact>
                <Fact label="List nomination">{yesNo(nomination.is_list)}</Fact>
                <Fact label="Authority date">{formatDate(nomination.authority_date)}</Fact>
              </dl>
              <p className="mt-5 text-sm">
                <SourceLink url={nomination.congress_gov_url}>This nomination on Congress.gov</SourceLink>
              </p>
            </Panel>

            <Panel level={2} title="Positions" eyebrow="As transmitted to the Senate">
              {nomination.positions.length === 0 ? (
                <DataState kind="empty" title="Congress.gov lists no positions for this nomination." />
              ) : (
                <ol className="divide-y divide-line">
                  {nomination.positions.map((position) => (
                    <li key={position.ordinal} className="py-3">
                      <p className="font-semibold text-ink">{position.position_title ?? "Position not stated"}</p>
                      <p className="mt-0.5 text-xs text-ink-soft">
                        {[position.organization, position.division].filter(Boolean).join(" · ")}
                      </p>
                      {position.nominee ? (
                        <dl className="mt-2 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                          <Fact label="Nominee">{position.nominee.name}</Fact>
                          <Fact label="State">{position.nominee.state}</Fact>
                          <Fact label="Succeeding">{position.nominee.predecessor_name}</Fact>
                          <Fact label="Effective">{formatDate(position.nominee.effective_date)}</Fact>
                        </dl>
                      ) : (
                        <p className="mt-1 text-sm text-ink-muted">
                          {position.nominee_count && position.nominee_count > 1
                            ? `${position.nominee_count.toLocaleString()} nominees; individual names are listed on Congress.gov.`
                            : "Nominee details are not available from Congress.gov yet."}
                        </p>
                      )}
                      {position.intro_text && <p className="mt-2 text-sm text-ink">{position.intro_text}</p>}
                    </li>
                  ))}
                </ol>
              )}
            </Panel>

            <Panel level={2} title="Actions" eyebrow="Oldest first, as recorded">
              {nomination.actions.length === 0 ? (
                <DataState kind="empty" title="Congress.gov lists no actions for this nomination." />
              ) : (
                <ol className="space-y-3 border-l-2 border-line pl-4">
                  {nomination.actions.map((action, index) => (
                    <li key={index} className="text-sm">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                        {[formatDate(action.action_date), action.action_type].filter(Boolean).join(" · ")}
                      </p>
                      <p className="mt-0.5 text-ink">{action.text}</p>
                    </li>
                  ))}
                </ol>
              )}
            </Panel>
          </>
        )}
      </div>
    </main>
  );
}
