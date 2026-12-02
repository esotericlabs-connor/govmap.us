/**
 * Shared pieces of the Executive workspace: the sub-navigation, plain GET
 * filter forms (filtering works without client JavaScript), paging links and
 * outbound source links that only ever render http(s) URLs.
 */

import Link from "next/link";
import type { ReactNode } from "react";

import { formatDate } from "@/components/DetailKit";
import { DOCUMENT_KIND_LABELS, documentHref } from "@/lib/executive.mjs";
import type { DocumentListItem, FacetCount } from "@/lib/executive-types";
import { externalHref } from "@/lib/safe-url.mjs";

export const linkClass = "font-semibold text-govblue-600 underline-offset-2 hover:underline";
export const controlClass = "h-10 min-w-0 rounded-lg border border-line bg-canvas px-3 text-base text-ink outline-none focus:border-govblue-600 focus:ring-2 focus:ring-govblue-600/20 sm:text-sm";
export const labelClass = "flex min-w-0 flex-col gap-1 text-xs font-semibold text-ink-soft";

/** Display names for the Executive sources, keyed by registered source name. */
export const EXECUTIVE_SOURCE_LABELS: Readonly<Record<string, string>> = {
  usaspending_agencies: "USAspending agency budgets",
  federal_register: "Federal Register documents",
  govinfo_presidential: "GovInfo presidential compilation",
  congress_nominations: "Congress.gov nominations",
};

const PAGES = [
  { id: "overview", href: "/executive", label: "Agencies" },
  { id: "documents", href: "/executive/documents", label: "Documents & rules" },
  { id: "nominations", href: "/executive/nominations", label: "Nominations" },
  { id: "compilation", href: "/executive/presidential-compilation", label: "Presidential compilation" },
] as const;

export type ExecutivePage = (typeof PAGES)[number]["id"];

export function ExecutiveNav({ current }: { current: ExecutivePage }) {
  return (
    <nav aria-label="Executive branch" className="flex flex-wrap gap-2">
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

/** Select options for a fixed label set, each annotated with its facet count. */
export function facetOptions(labels: Readonly<Record<string, string>>, facets: FacetCount[], all: string) {
  const counts = new Map(facets.map((facet) => [facet.value, facet.count]));
  return [
    { value: "", label: all },
    ...Object.entries(labels).map(([value, label]) => ({
      value,
      label: `${label} (${(counts.get(value) ?? 0).toLocaleString()})`,
    })),
  ];
}

export function FilterForm({
  action,
  label,
  clear,
  children,
}: {
  action: string;
  label: string;
  /** Shown as a "Clear filters" link when any filter is set. */
  clear: boolean;
  children: ReactNode;
}) {
  return (
    <form method="get" action={action} role="search" aria-label={label} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{children}</div>
      <div className="flex items-center gap-4">
        <button type="submit" className="h-10 rounded-lg bg-govnavy px-4 text-sm font-semibold text-white hover:bg-govblue-600">
          Apply filters
        </button>
        {clear && <Link href={action} className={linkClass}>Clear filters</Link>}
      </div>
    </form>
  );
}

export function SelectField({
  name,
  label,
  value,
  options,
}: {
  name: string;
  label: string;
  value: string;
  options: { value: string; label: string }[];
}) {
  return (
    <label className={labelClass}>
      {label}
      <select name={name} defaultValue={value} className={controlClass}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>{option.label}</option>
        ))}
      </select>
    </label>
  );
}

export function Pager({
  label,
  offset,
  shown,
  total,
  pageSize,
  href,
}: {
  label: string;
  offset: number;
  shown: number;
  total: number;
  pageSize: number;
  href: (offset: number) => string;
}) {
  if (offset === 0 && offset + shown >= total) return null;
  return (
    <nav aria-label={label} className="flex items-center gap-5 py-3 text-sm font-semibold text-govblue-600">
      {offset > 0 && <Link href={href(Math.max(0, offset - pageSize))}>Previous</Link>}
      {offset + shown < total && <Link href={href(offset + pageSize)}>Next</Link>}
    </nav>
  );
}

/** An outbound link to a source record; renders plain text if the URL is unsafe. */
export function SourceLink({ url, children }: { url: string | null; children: ReactNode }) {
  const href = externalHref(url);
  if (!href) return <span>{children}</span>;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={linkClass}>
      {children}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

/** A labelled fact for detail pages; omitted entirely when there is no value. */
export function Fact({ label, children }: { label: string; children: ReactNode }) {
  if (children === null || children === undefined || children === "") return null;
  return (
    <div className="min-w-0">
      <dt className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">{label}</dt>
      <dd className="mt-0.5 break-words text-sm text-ink">{children}</dd>
    </div>
  );
}

/** Federal Register documents, newest first, as published. */
export function DocumentItems({ documents }: { documents: DocumentListItem[] }) {
  return (
    <ol className="divide-y divide-line">
      {documents.map((document) => (
        <li key={document.document_number} className="py-3">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
            {[
              DOCUMENT_KIND_LABELS[document.kind],
              document.subtype,
              document.executive_order_number !== null ? `E.O. ${document.executive_order_number}` : null,
            ].filter(Boolean).join(" · ")}
          </p>
          <Link className={`${linkClass} mt-0.5 block`} href={documentHref(document.document_number)}>
            {document.title}
          </Link>
          <p className="mt-0.5 text-xs text-ink-soft">
            Published {formatDate(document.publication_date)}
            {document.citation ? ` · ${document.citation}` : ""}
            {document.agency_names.length > 0 ? ` · ${document.agency_names.join(", ")}` : ""}
          </p>
        </li>
      ))}
    </ol>
  );
}
