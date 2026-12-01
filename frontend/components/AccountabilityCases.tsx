import Link from "next/link";

import type { AccountabilityCase } from "@/lib/api";
import {
  formatCaseDate,
  OUTCOME_LABELS,
  outcomeKind,
  sourceTextSegments,
  STATUS_LABELS,
  TOPIC_LABELS,
} from "@/lib/accountability.mjs";
import { externalHref } from "@/lib/safe-url.mjs";

const chip = "rounded-full px-2.5 py-0.5 text-xs font-semibold";

function dateRange(c: AccountabilityCase): string {
  if (c.consequences.length === 0) return "";
  const dates = c.consequences.map((event) => event.date);
  const first = dates.reduce((a, b) => (b.earliest < a.earliest ? b : a));
  const last = dates.reduce((a, b) => (b.latest > a.latest ? b : a));
  const from = formatCaseDate(first);
  const to = formatCaseDate(last);
  return from === to ? from : `${from} – ${to}`;
}

function SourceText({ text }: { text: string }) {
  return (
    <>
      {sourceTextSegments(text).map((segment, i) =>
        segment.href ? (
          <a
            key={i}
            href={segment.href}
            target="_blank"
            rel="noopener noreferrer nofollow"
            className="font-medium text-govblue-600 underline decoration-govblue-600/30 underline-offset-2 hover:decoration-govblue-600"
          >
            {segment.text}
          </a>
        ) : (
          <span key={i}>{segment.text}</span>
        ),
      )}
    </>
  );
}

function OutcomeChip({ tag }: { tag: string }) {
  const upheld = outcomeKind(tag) === "upheld";
  return (
    <span
      className={`${chip} ${upheld ? "bg-red-100/80 text-red-800" : "bg-slate-warm-100 text-slate-warm-600"}`}
      title={upheld ? "GovTrack marks this outcome as the allegation being upheld" : "GovTrack notes this outcome does not indicate guilt"}
    >
      {OUTCOME_LABELS[tag] ?? tag}
    </span>
  );
}

function CaseCard({ item, showPerson }: { item: AccountabilityCase; showPerson: boolean }) {
  const person = item.person;
  const where = [person.state, person.chamber === "senate" ? "Senate" : person.chamber === "house" ? "House" : null]
    .filter(Boolean)
    .join(" · ");
  return (
    <article className="rounded-xl border border-slate-warm-200 bg-white p-5 shadow-sm">
      {showPerson && (
        <p className="text-sm font-semibold text-govnavy">
          {person.has_profile ? (
            <Link href={`/members/${person.bioguide_id}`} className="hover:text-govblue-600">
              {person.name}
            </Link>
          ) : (
            person.name
          )}
          {where && <span className="ml-2 font-normal text-slate-warm-500">{where}</span>}
          {!person.has_profile && <span className="ml-2 font-normal text-slate-warm-400">Former member</span>}
        </p>
      )}
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <span className="text-xs text-slate-warm-500">{dateRange(item)}</span>
        <span className={`${chip} ${item.source_status === "unresolved" ? "bg-amber-100/80 text-amber-800" : "bg-slate-warm-100 text-slate-warm-600"}`}>
          {STATUS_LABELS[item.source_status]}
        </span>
        {item.topic_tags.map((tag) => (
          <span key={tag} className={`${chip} border border-slate-warm-200 text-slate-warm-600`}>
            {TOPIC_LABELS[tag] ?? tag}
          </span>
        ))}
        {item.corrected && (
          <span className={`${chip} bg-govblue-600/10 text-govblue-600`} title="The source revised this record after an earlier revision">
            Revised by source
          </span>
        )}
      </div>
      <h3 className="mt-2 font-semibold text-slate-800">Accused of {item.allegation}</h3>
      <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-slate-warm-600">
        <SourceText text={item.text} />
      </p>
      {item.outcome_tags.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-warm-500">Outcomes</span>
          {item.outcome_tags.map((tag) => <OutcomeChip key={tag} tag={tag} />)}
        </div>
      )}
      <details className="mt-3">
        <summary className="cursor-pointer text-sm font-semibold text-govblue-600">
          Timeline ({item.consequences.length})
        </summary>
        <ol className="mt-3 space-y-3 border-l border-slate-warm-200 pl-4">
          {item.consequences.map((event, i) => (
            <li key={i} className="text-sm text-slate-warm-600">
              <p className="text-xs font-semibold text-slate-warm-500">{formatCaseDate(event.date)}</p>
              <p className="mt-0.5">
                {event.text ?? `${event.body} ${event.action}.`}
              </p>
              {(event.tags.length > 0 || event.links.length > 0) && (
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  {event.tags.map((tag) => <OutcomeChip key={tag} tag={tag} />)}
                  {event.links.map((link, j) => {
                    const href = externalHref(link);
                    return href ? (
                      <a
                        key={j}
                        href={href}
                        target="_blank"
                        rel="noopener noreferrer nofollow"
                        className="text-xs font-semibold text-govblue-600 hover:underline"
                      >
                        Source{event.links.length > 1 ? ` ${j + 1}` : ""}
                      </a>
                    ) : null;
                  })}
                </div>
              )}
            </li>
          ))}
        </ol>
      </details>
    </article>
  );
}

/** Published cases exactly as the source states them: no scores, no ranking,
 *  and no inference beyond GovTrack's own tag definitions. */
export function AccountabilityCases({
  cases,
  showPerson = true,
}: {
  cases: AccountabilityCase[];
  showPerson?: boolean;
}) {
  return (
    <div className="space-y-4">
      {cases.map((item) => (
        <CaseCard key={item.case_id} item={item} showPerson={showPerson} />
      ))}
    </div>
  );
}

export function AccountabilitySourceNote({ revision }: { revision: string }) {
  return (
    <p className="text-xs leading-relaxed text-slate-warm-500">
      Records from GovTrack&rsquo;s{" "}
      <a
        href="https://github.com/govtrack/misconduct"
        target="_blank"
        rel="noopener noreferrer"
        className="font-semibold text-govblue-600 hover:underline"
      >
        congressional misconduct database
      </a>{" "}
      at pinned revision <code className="font-mono">{revision.slice(0, 12)}</code>, shown only after
      identity and revision reconciliation. Investigations, settlements and resignations do not imply
      guilt, and a case without a finding does not imply innocence. The dataset is CC0; linked
      sources keep their own terms.
    </p>
  );
}
