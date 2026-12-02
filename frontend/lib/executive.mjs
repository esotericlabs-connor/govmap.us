/**
 * Display and query rules for the Executive workspace. Amounts arrive as
 * decimal strings and are handled in integer cents (see money.mjs), never as
 * floating-point numbers. Query readers mirror the API's own bounds so an
 * invalid URL is explained on the page instead of surfacing as a load error.
 */

import { moneyCents } from "./money.mjs";

/** @type {Readonly<Record<string, string>>} */
export const BRANCH_LABELS = Object.freeze({
  executive: "Executive branch",
  legislative: "Legislative branch",
  judicial: "Judicial branch",
});

/** @type {Readonly<Record<string, string>>} */
export const DOCUMENT_KIND_LABELS = Object.freeze({
  presidential_document: "Presidential document",
  rule: "Final rule",
  proposed_rule: "Proposed rule",
});

/** Derived from published Congress.gov actions; "pending" means no final
 *  Senate outcome or committee report has been recorded yet.
 *  @type {Readonly<Record<string, string>>} */
export const NOMINATION_STATUS_LABELS = Object.freeze({
  pending: "Received, no committee report",
  reported: "Reported by committee",
  confirmed: "Confirmed",
  withdrawn: "Withdrawn by the President",
  returned: "Returned to the President",
  rejected: "Rejected by the Senate",
});

/** @type {Readonly<Record<string, string>>} */
export const AGENCY_SORT_LABELS = Object.freeze({
  resources: "Budgetary resources",
  name: "Name",
});

export const PAGE_SIZE = 25;
const MAX_OFFSET = 1_000_000;
const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December"];

/**
 * The calendar month a federal fiscal-year period closes. Period 1 is October
 * of the previous calendar year; period 12 is September.
 * @param {number} fiscalYear
 * @param {number} period 1-12
 */
export function fiscalPeriodMonth(fiscalYear, period) {
  if (!Number.isInteger(period) || period < 1 || period > 12) {
    throw new RangeError("fiscal period must be 1-12");
  }
  const month = (period + 8) % 12;
  return `${MONTHS[month]} ${period <= 3 ? fiscalYear - 1 : fiscalYear}`;
}

/**
 * A fiscal year's reporting state from its latest reported period.
 * @param {number} fiscalYear
 * @param {number | null} latestPeriod
 */
export function fiscalYearCoverage(fiscalYear, latestPeriod) {
  if (latestPeriod === null) return `FY ${fiscalYear} · no periods reported`;
  if (latestPeriod === 12) return `FY ${fiscalYear} · complete`;
  return `FY ${fiscalYear} · through ${fiscalPeriodMonth(fiscalYear, latestPeriod)}`;
}

const SCALES = /** @type {const} */ ([
  [BigInt("100000000000000"), "trillion"],
  [BigInt("100000000000"), "billion"],
  [BigInt("100000000"), "million"],
]);

/**
 * Large amounts in words to two decimals ("$1.23 billion"), rounded half up in
 * integer cents; smaller amounts in whole dollars. Null is "Not reported".
 * @param {string | null} value
 */
export function formatMoneyScaled(value) {
  const cents = moneyCents(value);
  if (cents === null) return "Not reported";
  const negative = cents < BigInt(0);
  const absolute = negative ? -cents : cents;
  const sign = negative ? "-" : "";
  for (const [unit, word] of SCALES) {
    if (absolute >= unit) {
      const hundredths = (absolute * BigInt(100) + unit / BigInt(2)) / unit;
      const whole = hundredths / BigInt(100);
      const fraction = (hundredths % BigInt(100)).toString().padStart(2, "0");
      return `${sign}$${groupDigits(whole)}.${fraction} ${word}`;
    }
  }
  return `${sign}$${groupDigits((absolute + BigInt(50)) / BigInt(100))}`;
}

/** @param {bigint} value non-negative */
function groupDigits(value) {
  return value.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** @param {string} value */
function isIsoDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

/** A query check accepting only the keys of a label set.
 *  @param {Readonly<Record<string, string>>} labels */
export const oneOf = (labels) => /** @param {string} value */ (value) => Object.hasOwn(labels, value);
/** @param {string} value */
export const searchText = (value) => value.length <= 200;
/** @param {number} min @param {number} max */
export const intBetween = (min, max) => /** @param {string} value */ (value) =>
  /^\d{1,7}$/.test(value) && Number(value) >= min && Number(value) <= max;

/** @typedef {Record<string, (value: string) => boolean>} QuerySpec */

/** @type {QuerySpec} */
export const AGENCY_QUERY = Object.freeze({
  q: searchText,
  branch: oneOf(BRANCH_LABELS),
  fiscal_year: intBetween(2000, 2100),
  sort: oneOf(AGENCY_SORT_LABELS),
});

/** @type {QuerySpec} */
export const DOCUMENT_QUERY = Object.freeze({
  kind: oneOf(DOCUMENT_KIND_LABELS),
  agency_id: intBetween(1, 1_000_000),
  q: searchText,
  date_from: isIsoDate,
  date_to: isIsoDate,
});

/** @type {QuerySpec} */
export const NOMINATION_QUERY = Object.freeze({
  status: oneOf(NOMINATION_STATUS_LABELS),
  q: searchText,
});

/** @type {QuerySpec} */
export const NO_FILTERS = Object.freeze({});

/**
 * Reads the filters named in `spec` plus a page offset. An empty value means
 * "no filter"; anything the API would reject marks the whole query invalid.
 * @param {Record<string, string | string[] | undefined>} params
 * @param {QuerySpec} spec
 * @returns {{ filters: Record<string, string>, offset: number, invalid: boolean }}
 */
export function readExecutiveQuery(params, spec) {
  /** @param {string | string[] | undefined} value */
  const first = (value) => (Array.isArray(value) ? value[0] : value)?.trim() ?? "";
  /** @type {Record<string, string>} */
  const filters = {};
  let invalid = false;
  for (const [name, check] of Object.entries(spec)) {
    const value = first(params[name]);
    filters[name] = value;
    if (value && !check(value)) invalid = true;
  }
  if (filters.date_from && filters.date_to && filters.date_from > filters.date_to) invalid = true;
  const rawOffset = first(params.offset) || "0";
  const offset = Number(rawOffset);
  if (!/^\d+$/.test(rawOffset) || !Number.isSafeInteger(offset) || offset > MAX_OFFSET
    || offset % PAGE_SIZE !== 0) invalid = true;
  return { filters, offset: invalid ? 0 : offset, invalid };
}

/** @param {Record<string, string>} filters */
export function hasExecutiveFilters(filters) {
  return Object.values(filters).some((value) => value !== "");
}

/** @param {Record<string, string>} filters @param {number} offset */
export function executiveApiQuery(filters, offset) {
  const query = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
  for (const [name, value] of Object.entries(filters)) if (value) query.set(name, value);
  return query;
}

/** @param {string} path @param {Record<string, string>} filters @param {number} offset */
export function executivePageHref(path, filters, offset) {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(filters)) if (value) query.set(name, value);
  if (offset > 0) query.set("offset", String(offset));
  const search = query.toString();
  return search ? `${path}?${search}` : path;
}

/** @param {string} code USAspending toptier code */
export function agencyHref(code) {
  return `/executive/agencies/${encodeURIComponent(code)}`;
}

/** @param {string} number Federal Register document number */
export function documentHref(number) {
  return `/executive/documents/${encodeURIComponent(number)}`;
}

/** @param {number} congress @param {string} citation e.g. "PN12-3" */
export function nominationHref(congress, citation) {
  return `/executive/nominations/${congress}/${encodeURIComponent(citation)}`;
}
