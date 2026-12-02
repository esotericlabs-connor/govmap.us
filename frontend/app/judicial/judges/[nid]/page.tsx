import Link from "next/link";
import { notFound } from "next/navigation";

import { DataState } from "@/components/dashboard/DataState";
import { Panel } from "@/components/dashboard/Panel";
import { formatDate } from "@/components/DetailKit";
import { Fact, linkClass, SourceLink } from "@/components/ExecutiveKit";
import { CourtName, JudicialNav } from "@/components/JudicialKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet, HttpError } from "@/lib/api";
import { lifeYears, parseJudgeId, SERVICE_STATUS_LABELS } from "@/lib/judicial.mjs";
import type { JudgeDetail, JudicialService } from "@/lib/judicial-types";

export const dynamic = "force-dynamic";

type Params = Promise<{ nid: string }>;

async function load(nid: number): Promise<JudgeDetail | "missing" | null> {
  try {
    return await apiGet<JudgeDetail>(`/api/judicial/judges/${nid}`);
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) return "missing";
    console.error("Judge could not be loaded", error);
    return null;
  }
}

export async function generateMetadata({ params }: { params: Params }) {
  const nid = parseJudgeId((await params).nid);
  const judge = nid === null ? "missing" : await load(nid);
  return { title: judge && judge !== "missing" ? judge.name : "Federal judge" };
}

const optionalDate = (value: string | null) => (value ? formatDate(value) : null);

function withParty(president: string | null, party: string | null) {
  if (!president) return null;
  return party ? `${president} (${party})` : president;
}

function Service({ service }: { service: JudicialService }) {
  return (
    <Panel
      level={2}
      eyebrow={`${SERVICE_STATUS_LABELS[service.status]} · service ${service.sequence}`}
      title={<CourtName court={service.court} fallback={service.court_name} />}
    >
      <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Fact label="Court type">{service.court_type}</Fact>
        <Fact label="Appointment">{service.appointment_title}</Fact>
        <Fact label="Appointing President (party)">
          {withParty(service.appointing_president, service.appointing_party)}
        </Fact>
        <Fact label="Reappointing President (party)">
          {withParty(service.reappointing_president, service.reappointing_party)}
        </Fact>
        <Fact label="ABA rating">{service.aba_rating}</Fact>
        <Fact label="Recess appointment">{optionalDate(service.recess_appointment_date)}</Fact>
        <Fact label="Nominated">{optionalDate(service.nomination_date)}</Fact>
        <Fact label="Referred to committee">{optionalDate(service.committee_referral_date)}</Fact>
        <Fact label="Committee hearing">{optionalDate(service.hearing_date)}</Fact>
        <Fact label="Committee action">
          {service.committee_action
            ? [service.committee_action, optionalDate(service.committee_action_date)].filter(Boolean).join(", ")
            : null}
        </Fact>
        <Fact label="Senate vote">
          {service.senate_vote_type
            ? [service.senate_vote_type, service.ayes_nays].filter(Boolean).join(", ")
            : service.ayes_nays}
        </Fact>
        <Fact label="Confirmed">{optionalDate(service.confirmation_date)}</Fact>
        <Fact label="Commissioned">{optionalDate(service.commission_date)}</Fact>
        <Fact label="Chief judge">{service.chief_judge_years.length > 0 ? service.chief_judge_years.join(", ") : null}</Fact>
        <Fact label="Senior status">{optionalDate(service.senior_status_date)}</Fact>
        <Fact label="Service ended">
          {service.termination
            ? [service.termination, optionalDate(service.termination_date)].filter(Boolean).join(", ")
            : optionalDate(service.termination_date)}
        </Fact>
      </dl>
    </Panel>
  );
}

export default async function JudgePage({ params }: { params: Params }) {
  const nid = parseJudgeId((await params).nid);
  if (nid === null) notFound();
  const judge = await load(nid);
  if (judge === "missing") notFound();
  const years = judge ? lifeYears(judge.birth_year, judge.death_year, judge.birth_year_approximate) : null;

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner eyebrow="Federal judge" title={judge?.name ?? "Federal judge"}>
        {years ? `${years} · ` : ""}Federal Judicial Center record {nid}
      </PageBanner>
      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <JudicialNav current="judges" />
        <Link className={linkClass} href="/judicial/judges">← All judges</Link>
        {!judge ? (
          <DataState kind="error" title="This judge could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <>
            <p className="text-sm text-ink-soft">
              {judge.services.length === 1 ? "One judicial service" : `${judge.services.length} judicial services`},
              in the order the FJC records them.{" "}
              <SourceLink url={judge.fjc_url}>Biographical Directory entry</SourceLink>
            </p>
            {judge.services.map((service) => (
              <Service key={service.sequence} service={service} />
            ))}
            <DataState kind="partial" title="About these records">
              The party shown is the appointing President&rsquo;s, not the judge&rsquo;s; the FJC does not
              record a judge&rsquo;s own party. Dates and outcomes are as the FJC publishes them.
            </DataState>
          </>
        )}
      </div>
    </main>
  );
}
