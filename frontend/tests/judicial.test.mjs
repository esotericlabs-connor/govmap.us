import assert from "node:assert/strict";
import { test } from "node:test";

import { readExecutiveQuery } from "../lib/executive.mjs";
import {
  courtHref,
  isCourtCode,
  JUDGE_QUERY,
  judgeHref,
  lifeYears,
  OPINION_QUERY,
  parseJudgeId,
  summarizeDaily,
  TERM_QUERY,
  termLabel,
  VACANCY_QUERY,
} from "../lib/judicial.mjs";

test("judge ids accept only what the API route accepts", () => {
  assert.equal(parseJudgeId("1"), 1);
  assert.equal(parseJudgeId("2147483647"), 2147483647);
  assert.equal(parseJudgeId("2147483648"), null);
  assert.equal(parseJudgeId("0"), null);
  assert.equal(parseJudgeId("012"), null);
  assert.equal(parseJudgeId("1e3"), null);
  assert.equal(parseJudgeId("-4"), null);
  assert.equal(parseJudgeId(""), null);
});

test("court codes keep GovInfo's mixed case and reject anything else", () => {
  assert.ok(isCourtCode("nysd"));
  assert.ok(isCourtCode("caDC"));
  assert.ok(isCourtCode("ca13"));
  assert.ok(!isCourtCode("a"));
  assert.ok(!isCourtCode("toolong7"));
  assert.ok(!isCourtCode("ca-1"));
  assert.ok(!isCourtCode("../x"));
});

test("judicial links are built from ids, with court codes encoded", () => {
  assert.equal(judgeHref(1234), "/judicial/judges/1234");
  assert.equal(courtHref("caDC"), "/judicial/courts/caDC");
});

test("judicial queries reject values the API would refuse", () => {
  assert.equal(readExecutiveQuery({ status: "senior", court: "caDC" }, JUDGE_QUERY).invalid, false);
  assert.equal(readExecutiveQuery({ status: "retired" }, JUDGE_QUERY).invalid, true);
  assert.equal(readExecutiveQuery({ court: "ca 1" }, JUDGE_QUERY).invalid, true);
  assert.equal(readExecutiveQuery({ q: "x".repeat(201) }, JUDGE_QUERY).invalid, true);
  assert.equal(readExecutiveQuery({ kind: "national" }, OPINION_QUERY).invalid, false);
  // "unlisted" is a facet the API reports, not a filter it accepts.
  assert.equal(readExecutiveQuery({ kind: "unlisted" }, OPINION_QUERY).invalid, true);
  assert.equal(readExecutiveQuery({ kind: "emergency" }, VACANCY_QUERY).invalid, false);
  assert.equal(readExecutiveQuery({ kind: "pending" }, VACANCY_QUERY).invalid, true);
  assert.equal(readExecutiveQuery({ term: "2024" }, TERM_QUERY).invalid, false);
  assert.equal(readExecutiveQuery({ term: "1999" }, TERM_QUERY).invalid, true);
});

test("life years keep the FJC's approximate mark and omit unknowns", () => {
  assert.equal(lifeYears(1950, null), "Born 1950");
  assert.equal(lifeYears(1890, 1970), "1890–1970");
  assert.equal(lifeYears(1790, 1850, true), "ca. 1790–1850");
  assert.equal(lifeYears(null, 1850), "Died 1850");
  assert.equal(lifeYears(null, null), null);
});

test("terms are named for the October they open", () => {
  assert.equal(termLabel(2025), "October Term 2025");
});

test("a daily series reports its total and earliest busiest day", () => {
  assert.deepEqual(summarizeDaily([]), { total: 0, busiest: null });
  assert.deepEqual(summarizeDaily([{ day: "2025-01-01", count: 0 }]), { total: 0, busiest: null });
  assert.deepEqual(
    summarizeDaily([
      { day: "2025-01-01", count: 2 },
      { day: "2025-01-02", count: 5 },
      { day: "2025-01-03", count: 5 },
    ]),
    { total: 12, busiest: { day: "2025-01-02", count: 5 } },
  );
});
