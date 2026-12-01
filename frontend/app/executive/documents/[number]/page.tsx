import Link from "next/link";
import { notFound } from "next/navigation";

import { DataState } from "@/components/dashboard/DataState";
import { Panel } from "@/components/dashboard/Panel";
import { formatDate } from "@/components/DetailKit";
import { ExecutiveNav, Fact, linkClass, SourceLink } from "@/components/ExecutiveKit";
import { PageBanner } from "@/components/PageBanner";
import { apiGet, HttpError } from "@/lib/api";
import { DOCUMENT_KIND_LABELS, documentHref } from "@/lib/executive.mjs";
import type { DocumentDetail } from "@/lib/executive-types";

export const dynamic = "force-dynamic";

type Params = Promise<{ number: string }>;

const NUMBER = /^[A-Za-z0-9-]{1,40}$/;

async function load(number: string): Promise<DocumentDetail | "missing" | null> {
  try {
    return await apiGet<DocumentDetail>(`/api/executive/documents/${encodeURIComponent(number)}`);
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) return "missing";
    console.error("Federal Register document could not be loaded", error);
    return null;
  }
}

export async function generateMetadata({ params }: { params: Params }) {
  const { number } = await params;
  const document = NUMBER.test(number) ? await load(number) : "missing";
  return { title: document && document !== "missing" ? document.title : "Federal Register document" };
}

function DocumentLinks({ documents }: { documents: string[] }) {
  return (
    <>
      {documents.map((number, index) => (
        <span key={number}>
          {index > 0 && ", "}
          <Link className={linkClass} href={documentHref(number)}>{number}</Link>
        </span>
      ))}
    </>
  );
}

export default async function DocumentPage({ params }: { params: Params }) {
  const { number } = await params;
  if (!NUMBER.test(number)) notFound();
  const document = await load(number);
  if (document === "missing") notFound();

  return (
    <main className="min-h-screen bg-canvas pb-20">
      <PageBanner
        eyebrow={document ? DOCUMENT_KIND_LABELS[document.kind] : "Federal Register document"}
        title={document?.title ?? "Federal Register document"}
      >
        Federal Register document {number}
        {document ? ` · published ${formatDate(document.publication_date)}` : ""}
      </PageBanner>
      <div className="mx-auto max-w-5xl space-y-7 px-6 pt-8">
        <ExecutiveNav current="documents" />
        <Link className={linkClass} href="/executive/documents">← All documents</Link>
        {!document ? (
          <DataState kind="error" title="This document could not load">
            Please try again or check the <Link className={linkClass} href="/status">data pipeline status</Link>.
          </DataState>
        ) : (
          <>
            {document.correction_of && (
              <DataState kind="partial" title="This document is a correction">
                It corrects <DocumentLinks documents={[document.correction_of]} />.
              </DataState>
            )}
            {document.corrections.length > 0 && (
              <DataState kind="partial" title="This document has been corrected">
                See <DocumentLinks documents={document.corrections} />.
              </DataState>
            )}

            <Panel level={2} title="Publication details" eyebrow="Federal Register">
              <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <Fact label="Type">
                  {[DOCUMENT_KIND_LABELS[document.kind], document.subtype].filter(Boolean).join(" · ")}
                </Fact>
                <Fact label="Executive order">
                  {document.executive_order_number !== null ? String(document.executive_order_number) : null}
                </Fact>
                <Fact label="Proclamation">{document.proclamation_number}</Fact>
                <Fact label="Presidential document number">{document.presidential_document_number}</Fact>
                <Fact label="President">{document.president_name}</Fact>
                <Fact label="Signed">{formatDate(document.signing_date)}</Fact>
                <Fact label="Published">{formatDate(document.publication_date)}</Fact>
                <Fact label="Effective">{formatDate(document.effective_on)}</Fact>
                <Fact label="Comments close">{formatDate(document.comments_close_on)}</Fact>
                <Fact label="Citation">{document.citation}</Fact>
                <Fact label="Action">{document.action}</Fact>
                <Fact label="Significant under E.O. 12866">
                  {document.significant === null ? null : document.significant ? "Yes" : "No"}
                </Fact>
                <Fact label="Docket">{document.docket_ids.join(", ")}</Fact>
                <Fact label="Regulation identifier (RIN)">{document.regulation_id_numbers.join(", ")}</Fact>
              </dl>
              {document.abstract && (
                <div className="mt-5 border-t border-line pt-4">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                    Summary as published
                  </h3>
                  <p className="mt-1 text-sm leading-relaxed text-ink">{document.abstract}</p>
                </div>
              )}
              <p className="mt-5 flex flex-wrap gap-x-6 gap-y-1 text-sm">
                <SourceLink url={document.html_url}>Official text on FederalRegister.gov</SourceLink>
                {document.pdf_url && <SourceLink url={document.pdf_url}>Printed edition (PDF)</SourceLink>}
              </p>
            </Panel>

            {document.agencies.length > 0 && (
              <Panel level={2} title="Issuing agencies" eyebrow="As listed by the Federal Register">
                <ul className="space-y-1.5 text-sm">
                  {document.agencies.map((agency) => (
                    <li key={agency.id}>
                      <Link className={linkClass} href={`/executive/documents?agency_id=${agency.id}`}>{agency.name}</Link>
                      <span className="text-ink-muted"> · more documents</span>
                    </li>
                  ))}
                </ul>
              </Panel>
            )}
          </>
        )}
      </div>
    </main>
  );
}
