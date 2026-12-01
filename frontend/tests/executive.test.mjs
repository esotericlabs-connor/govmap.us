import assert from "node:assert/strict";
import { test } from "node:test";

import {
  AGENCY_QUERY,
  DOCUMENT_QUERY,
  executiveApiQuery,
  executivePageHref,
  fiscalPeriodMonth,
  fiscalYearCoverage,
  formatMoneyScaled,
  hasExecutiveFilters,
  NO_FILTERS,
  nominationHref,
  NOMINATION_QUERY,
  readExecutiveQuery,
} from "../lib/executive.mjs";

test("fiscal periods map to the month they close", () => {
  assert.equal(fiscalPeriodMonth(2025, 1), "October 2024");
  assert.equal(fiscalPeriodMonth(2025, 3), "December 2024");
  assert.equal(fiscalPeriodMonth(2025, 4), "January 2025");
  assert.equal(fiscalPeriodMonth(2025, 12), "September 2025");
  assert.throws(() => fiscalPeriodMonth(2025, 0), RangeError);
  assert.throws(() => fiscalPeriodMonth(2025, 13), RangeError);
});

test("a fiscal year is complete only at its final period", () => {
  assert.equal(fiscalYearCoverage(2024, 12), "FY 2024 · complete");
  assert.equal(fiscalYearCoverage(2025, 6), "FY 2025 · through March 2025");
  assert.equal(fiscalYearCoverage(2025, null), "FY 2025 · no periods reported");
});

test("large amounts scale in exact cents and round half up", () => {
  assert.equal(formatMoneyScaled(null), "Not reported");
  assert.equal(formatMoneyScaled("1234567890123.45"), "$1.23 trillion");
  assert.equal(formatMoneyScaled("1235000000.00"), "$1.24 billion");
  assert.equal(formatMoneyScaled("1234999999.99"), "$1.23 billion");
  assert.equal(formatMoneyScaled("2500000.00"), "$2.50 million");
  assert.equal(formatMoneyScaled("999999.49"), "$999,999");
  assert.equal(formatMoneyScaled("999999.50"), "$1,000,000");
  assert.equal(formatMoneyScaled("-3000000000.00"), "-$3.00 billion");
  assert.equal(formatMoneyScaled("0.00"), "$0");
  // Beyond Number's safe integers, digits are never lost.
  assert.equal(formatMoneyScaled("98765432109876543.21"), "$98,765.43 trillion");
  assert.throws(() => formatMoneyScaled("1e9"), TypeError);
});

test("list queries accept the API's own bounds", () => {
  const agencies = readExecutiveQuery(
    { q: " defense ", branch: "executive", fiscal_year: "2025", sort: "name", offset: "50" },
    AGENCY_QUERY,
  );
  assert.deepEqual(agencies, {
    filters: { q: "defense", branch: "executive", fiscal_year: "2025", sort: "name" },
    offset: 50,
    invalid: false,
  });
  const documents = readExecutiveQuery(
    { kind: "rule", agency_id: "12", date_from: "2025-01-01", date_to: "2025-01-31" },
    DOCUMENT_QUERY,
  );
  assert.equal(documents.invalid, false);
  assert.equal(readExecutiveQuery({ status: ["confirmed", "pending"] }, NOMINATION_QUERY).filters.status, "confirmed");
  assert.equal(readExecutiveQuery({}, NO_FILTERS).invalid, false);
});

test("list queries the API would reject are flagged, not passed through", () => {
  const cases = [
    [{ branch: "independent" }, AGENCY_QUERY],
    [{ fiscal_year: "1999" }, AGENCY_QUERY],
    [{ fiscal_year: "20x5" }, AGENCY_QUERY],
    [{ sort: "obligations" }, AGENCY_QUERY],
    [{ q: "x".repeat(201) }, AGENCY_QUERY],
    [{ kind: "notice" }, DOCUMENT_QUERY],
    [{ agency_id: "0" }, DOCUMENT_QUERY],
    [{ date_from: "2025-02-30" }, DOCUMENT_QUERY],
    [{ date_from: "2025-02-01", date_to: "2025-01-31" }, DOCUMENT_QUERY],
    [{ status: "approved" }, NOMINATION_QUERY],
    [{ offset: "10" }, NO_FILTERS],
    [{ offset: "-25" }, NO_FILTERS],
    [{ offset: "1000025" }, NO_FILTERS],
  ];
  for (const [params, spec] of cases) {
    const result = readExecutiveQuery(params, spec);
    assert.equal(result.invalid, true, JSON.stringify(params));
    assert.equal(result.offset, 0);
  }
});

test("links and API queries carry only the filters that are set", () => {
  const filters = { kind: "rule", agency_id: "", q: "water quality" };
  assert.equal(hasExecutiveFilters(filters), true);
  assert.equal(hasExecutiveFilters({ kind: "", q: "" }), false);
  assert.equal(executiveApiQuery(filters, 25).toString(), "limit=25&offset=25&kind=rule&q=water+quality");
  assert.equal(executivePageHref("/executive/documents", filters, 0), "/executive/documents?kind=rule&q=water+quality");
  assert.equal(executivePageHref("/executive/documents", { kind: "" }, 0), "/executive/documents");
  assert.equal(nominationHref(119, "PN12-3"), "/executive/nominations/119/PN12-3");
});
