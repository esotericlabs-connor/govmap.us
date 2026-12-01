import assert from "node:assert/strict";
import { test } from "node:test";

import {
  accountabilityApiQuery,
  accountabilityPageHref,
  formatCaseDate,
  hasFilters,
  OUTCOME_LABELS,
  outcomeKind,
  readAccountabilityQuery,
  sourceTextSegments,
} from "../lib/accountability.mjs";

test("only GovTrack's upheld tags are presented as findings", () => {
  for (const tag of ["resignation", "settlement"]) assert.equal(outcomeKind(tag), "not-a-finding");
  for (const tag of Object.keys(OUTCOME_LABELS).filter((t) => !["resignation", "settlement"].includes(t))) {
    assert.equal(outcomeKind(tag), "upheld");
  }
});

test("dates keep the source precision", () => {
  assert.equal(formatCaseDate({ value: "1998", precision: "year" }), "1998");
  assert.equal(formatCaseDate({ value: "2019-03", precision: "month" }), "March 2019");
  assert.equal(formatCaseDate({ value: "2019-03-05", precision: "day" }), "March 5, 2019");
  assert.equal(formatCaseDate({ value: "garbage", precision: "day" }), "garbage");
});

test("only http(s) Markdown links become anchors", () => {
  assert.deepEqual(
    sourceTextSegments("See [the report](https://ethics.house.gov/a(b)c) and [bad](javascript:alert(1)) now."),
    [
      { text: "See " },
      { text: "the report", href: "https://ethics.house.gov/a(b)c" },
      { text: " and bad now." },
    ],
  );
  assert.deepEqual(sourceTextSegments("<script>x</script> [x](/relative)"), [{ text: "<script>x</script> x" }]);
  assert.deepEqual(sourceTextSegments(""), []);
});

test("query validation mirrors the API bounds", () => {
  assert.deepEqual(readAccountabilityQuery({}), {
    filters: { topic: "", outcome: "", status: "", year_from: "", year_to: "" },
    offset: 0,
    invalid: false,
  });
  const ok = readAccountabilityQuery({ topic: "crime", outcome: "plea", status: "unspecified", year_from: "1990", year_to: "2000", offset: "25" });
  assert.equal(ok.invalid, false);
  assert.equal(ok.offset, 25);
  for (const params of [
    { topic: "constructor" },
    { outcome: "toString" },
    { status: "closed" },
    { year_from: "1788" },
    { year_to: "20000" },
    { year_from: "2001", year_to: "2000" },
    { offset: "-25" },
    { offset: "13" },
    { offset: "1000025" },
  ]) {
    assert.equal(readAccountabilityQuery(params).invalid, true, JSON.stringify(params));
  }
});

test("page and API links carry only set filters", () => {
  const { filters } = readAccountabilityQuery({ topic: "ethics", year_to: "2010" });
  assert.equal(hasFilters(filters), true);
  assert.equal(accountabilityPageHref(filters, 0), "/accountability?topic=ethics&year_to=2010");
  assert.equal(accountabilityPageHref(filters, 50), "/accountability?topic=ethics&year_to=2010&offset=50");
  assert.equal(accountabilityApiQuery(filters, 50).toString(), "limit=25&offset=50&topic=ethics&year_to=2010");
  assert.equal(accountabilityPageHref(readAccountabilityQuery({}).filters, 0), "/accountability");
});
