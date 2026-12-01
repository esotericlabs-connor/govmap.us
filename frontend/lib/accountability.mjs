/**
 * Display rules for reconciled GovTrack accountability records. Labels follow
 * the GovTrack README at the pinned revision: only the "upheld" outcome tags
 * mark a finding against the member; investigations, settlements and
 * resignations do not imply guilt, and the absence of a finding does not imply
 * innocence. No score or ranking is ever derived from these tags.
 */

import { externalHref } from "./safe-url.mjs";

/** @type {Readonly<Record<string, string>>} */
export const TOPIC_LABELS = Object.freeze({
  corruption: "Corruption",
  crime: "Crime",
  elections: "Elections",
  ethics: "Ethics (congressional rules)",
  "sexual-harassment-abuse": "Sexual harassment or abuse",
});

/** @type {Readonly<Record<string, string>>} */
export const OUTCOME_LABELS = Object.freeze({
  censure: "Censured",
  confirmation: "Allegation confirmed",
  contempt: "Held in contempt",
  conviction: "Convicted",
  exclusion: "Excluded from seat",
  expulsion: "Expelled",
  fined: "Fined",
  plea: "Guilty or no-contest plea",
  reprimand: "Reprimanded",
  resignation: "Resigned",
  settlement: "Monetary settlement",
});

/** GovTrack: these tags mark that the allegation was upheld. */
export const UPHELD_OUTCOMES = Object.freeze([
  "censure",
  "confirmation",
  "contempt",
  "conviction",
  "exclusion",
  "expulsion",
  "fined",
  "plea",
  "reprimand",
]);

/** @type {Readonly<Record<string, string>>} */
export const STATUS_LABELS = Object.freeze({
  resolved: "Resolved",
  unresolved: "Unresolved",
  unspecified: "Status not stated by source",
});

/** @param {string} tag @returns {"upheld" | "not-a-finding"} */
export function outcomeKind(tag) {
  return UPHELD_OUTCOMES.includes(tag) ? "upheld" : "not-a-finding";
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December"];

/**
 * A source date at its own precision; a year-only date is never widened into
 * a specific day.
 * @param {{ value: string, precision: "year" | "month" | "day" }} date
 */
export function formatCaseDate(date) {
  const match = /^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$/.exec(date.value);
  if (!match) return date.value;
  const [, year, month, day] = match;
  const monthName = month ? MONTHS[Number(month) - 1] : undefined;
  if (date.precision === "year" || !monthName) return year;
  if (date.precision === "month" || !day) return `${monthName} ${year}`;
  return `${monthName} ${Number(day)}, ${year}`;
}

// `[label](url)`, allowing one level of balanced parentheses inside the URL
// (common in Wikipedia links). Anything else stays literal text.
const MARKDOWN_LINK = /\[([^[\]\n]{1,500})\]\(((?:[^\s()]|\([^\s()]*\)){1,8000})\)/g;

/**
 * GovTrack record summaries are Markdown "with light use of rich text like
 * links". Only links are honoured, and only absolute http(s) targets become
 * anchors; the rest renders as plain text, never as HTML.
 * @param {string} text
 * @returns {{ text: string, href?: string }[]}
 */
export function sourceTextSegments(text) {
  /** @type {{ text: string, href?: string }[]} */
  const segments = [];
  /** @param {string} value */
  const pushText = (value) => {
    if (!value) return;
    const last = segments.at(-1);
    if (last && last.href === undefined) last.text += value;
    else segments.push({ text: value });
  };
  let cursor = 0;
  for (const match of text.matchAll(MARKDOWN_LINK)) {
    const index = match.index ?? 0;
    pushText(text.slice(cursor, index));
    const href = externalHref(match[2]);
    if (href) segments.push({ text: match[1], href });
    else pushText(match[1]);
    cursor = index + match[0].length;
  }
  pushText(text.slice(cursor));
  return segments;
}

export const PAGE_SIZE = 25;
const YEAR_MIN = 1789;
const YEAR_MAX = 2100;

/**
 * @typedef {{ topic: string, outcome: string, status: string, year_from: string, year_to: string }} AccountabilityFilters
 */

/** @type {readonly (keyof AccountabilityFilters)[]} */
const FILTER_NAMES = ["topic", "outcome", "status", "year_from", "year_to"];

/**
 * Validates dashboard query parameters with the same bounds as the API, so an
 * invalid URL is explained on the page instead of surfacing as a load error.
 * @param {Record<string, string | string[] | undefined>} params
 */
export function readAccountabilityQuery(params) {
  /** @param {string | string[] | undefined} value */
  const first = (value) => (Array.isArray(value) ? value[0] : value)?.trim() ?? "";
  /** @type {AccountabilityFilters} */
  const filters = {
    topic: first(params.topic),
    outcome: first(params.outcome),
    status: first(params.status),
    year_from: first(params.year_from),
    year_to: first(params.year_to),
  };
  const rawOffset = first(params.offset) || "0";
  const offset = Number(rawOffset);
  /** @param {string} value */
  const badYear = (value) => !!value
    && (!/^\d{4}$/.test(value) || Number(value) < YEAR_MIN || Number(value) > YEAR_MAX);
  /** @param {Readonly<Record<string, string>>} labels @param {string} value */
  const unknown = (labels, value) => !!value && !Object.hasOwn(labels, value);
  const invalid = unknown(TOPIC_LABELS, filters.topic)
    || unknown(OUTCOME_LABELS, filters.outcome)
    || unknown(STATUS_LABELS, filters.status)
    || badYear(filters.year_from) || badYear(filters.year_to)
    || (!!filters.year_from && !!filters.year_to && Number(filters.year_from) > Number(filters.year_to))
    || !/^\d+$/.test(rawOffset) || !Number.isSafeInteger(offset)
    || offset > 1_000_000 || offset % PAGE_SIZE !== 0;
  return { filters, offset: invalid ? 0 : offset, invalid };
}

/** @param {AccountabilityFilters} filters */
export function hasFilters(filters) {
  return FILTER_NAMES.some((name) => filters[name] !== "");
}

/** @param {AccountabilityFilters} filters @param {number} offset */
export function accountabilityApiQuery(filters, offset) {
  const query = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
  for (const name of FILTER_NAMES) if (filters[name]) query.set(name, filters[name]);
  return query;
}

/** @param {AccountabilityFilters} filters @param {number} offset */
export function accountabilityPageHref(filters, offset) {
  const query = new URLSearchParams();
  for (const name of FILTER_NAMES) if (filters[name]) query.set(name, filters[name]);
  if (offset > 0) query.set("offset", String(offset));
  const search = query.toString();
  return search ? `/accountability?${search}` : "/accountability";
}
