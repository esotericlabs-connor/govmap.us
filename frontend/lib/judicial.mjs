/**
 * Display and query rules for the Judicial workspace. Query readers mirror the
 * bounds of backend/app/routers/judicial.py so an invalid URL is explained on
 * the page instead of surfacing as a load error; the shared reader, paging and
 * link helpers live in executive.mjs.
 */

import { intBetween, oneOf, searchText } from "./executive.mjs";

/** Derived from the FJC service record: a termination makes it former, a
 *  senior-status date on or before today makes it senior.
 *  @type {Readonly<Record<string, string>>} */
export const SERVICE_STATUS_LABELS = Object.freeze({
  active: "Active",
  senior: "Senior status",
  former: "Former",
});

/** @type {Readonly<Record<string, string>>} */
export const COURT_KIND_LABELS = Object.freeze({
  appellate: "Courts of appeals",
  district: "District courts",
  bankruptcy: "Bankruptcy courts",
  national: "National courts",
});

/** The four U.S. Courts listings, each kept separate as published.
 *  @type {Readonly<Record<string, string>>} */
export const VACANCY_KIND_LABELS = Object.freeze({
  current: "Current vacancies",
  future: "Future vacancies",
  emergency: "Judicial emergencies",
  confirmation: "Confirmations",
});

const MAX_NID = 2_147_483_647;

/** @param {string} value GovInfo court code, e.g. "nysd" or "caDC" */
export function isCourtCode(value) {
  return /^[A-Za-z0-9]{2,6}$/.test(value);
}

/**
 * An FJC judge id from a route segment, or null when the API would reject it.
 * @param {string} value
 * @returns {number | null}
 */
export function parseJudgeId(value) {
  if (!/^[1-9]\d{0,9}$/.test(value)) return null;
  const nid = Number(value);
  return nid <= MAX_NID ? nid : null;
}

/** @typedef {Record<string, (value: string) => boolean>} QuerySpec */

/** @type {QuerySpec} */
export const JUDGE_QUERY = Object.freeze({
  q: searchText,
  status: oneOf(SERVICE_STATUS_LABELS),
  court: isCourtCode,
});

/** @type {QuerySpec} */
export const COURT_QUERY = Object.freeze({ kind: oneOf(COURT_KIND_LABELS) });

/** @type {QuerySpec} */
export const VACANCY_QUERY = Object.freeze({ kind: oneOf(VACANCY_KIND_LABELS) });

/** @type {QuerySpec} */
export const OPINION_QUERY = Object.freeze({
  q: searchText,
  kind: oneOf(COURT_KIND_LABELS),
  court: isCourtCode,
});

/** @type {QuerySpec} */
export const TERM_QUERY = Object.freeze({ term: intBetween(2000, 2100) });

/** @param {number} nid FJC judge id */
export function judgeHref(nid) {
  return `/judicial/judges/${nid}`;
}

/** @param {string} code GovInfo court code */
export function courtHref(code) {
  return `/judicial/courts/${encodeURIComponent(code)}`;
}

/**
 * Birth and death years as the FJC publishes them; an approximate birth year
 * keeps its "ca." mark. Null when neither year is known.
 * @param {number | null} birthYear
 * @param {number | null} deathYear
 * @param {boolean} [approximate]
 * @returns {string | null}
 */
export function lifeYears(birthYear, deathYear, approximate = false) {
  const born = birthYear === null ? null : `${approximate ? "ca. " : ""}${birthYear}`;
  if (born && deathYear !== null) return `${born}–${deathYear}`;
  if (born) return `Born ${born}`;
  if (deathYear !== null) return `Died ${deathYear}`;
  return null;
}

/** The Court names each term for the October it opens: "October Term 2025".
 *  @param {number} term */
export function termLabel(term) {
  return `October Term ${term}`;
}

/**
 * Total and busiest day of a daily series; the busiest is the earliest day
 * with the highest count, and null when every count is zero.
 * @param {{ day: string; count: number }[]} days
 * @returns {{ total: number; busiest: { day: string; count: number } | null }}
 */
export function summarizeDaily(days) {
  let total = 0;
  /** @type {{ day: string; count: number } | null} */
  let busiest = null;
  for (const entry of days) {
    total += entry.count;
    if (entry.count > 0 && (busiest === null || entry.count > busiest.count)) busiest = entry;
  }
  return { total, busiest };
}
