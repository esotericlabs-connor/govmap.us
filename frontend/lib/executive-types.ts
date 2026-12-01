// Response shapes for /api/executive/*. Decimal amounts arrive as strings and
// dates as ISO strings; see backend/app/schemas/executive.py.

export type Branch = "executive" | "legislative" | "judicial";
export type DocumentKind = "presidential_document" | "rule" | "proposed_rule";
export type NominationStatus = "confirmed" | "withdrawn" | "returned" | "rejected" | "reported" | "pending";

export type FacetCount = { value: string; count: number };

export type SourceCoverage = { source: string; last_success: string | null };

export type ExecutiveOverview = {
  generated_at: string;
  agencies_by_branch: FacetCount[];
  reference_fiscal_year: number | null;
  reference_fiscal_year_complete: boolean;
  reference_budgetary_resources: string | null;
  reference_obligated: string | null;
  reference_outlayed: string | null;
  fr_agencies: number;
  fr_agencies_linked: number;
  documents_by_kind: FacetCount[];
  documents_since: string | null;
  nominations_by_status: FacetCount[];
  nominations_congress: number;
  nominations_backlog: number | null;
  compilation_packages: number;
  compilation_loaded: boolean;
  sources: SourceCoverage[];
};

export type AgencyListItem = {
  toptier_code: string;
  name: string;
  abbreviation: string | null;
  branch: Branch;
  fiscal_year: number | null;
  budgetary_resources: string | null;
  obligated: string | null;
  outlayed: string | null;
  latest_period: number | null;
  documents: number;
};

export type AgencyList = {
  loaded: boolean;
  fiscal_year: number | null;
  fiscal_year_complete: boolean;
  available_fiscal_years: number[];
  total: number;
  limit: number;
  offset: number;
  agencies: AgencyListItem[];
};

export type BudgetYear = {
  fiscal_year: number;
  budgetary_resources: string | null;
  obligated: string | null;
  outlayed: string | null;
  government_budgetary_resources: string | null;
  latest_period: number | null;
  complete: boolean;
};

export type FrAgencyRef = { id: number; name: string; url: string | null };

export type DocumentListItem = {
  document_number: string;
  kind: DocumentKind;
  subtype: string | null;
  title: string;
  publication_date: string;
  signing_date: string | null;
  effective_on: string | null;
  executive_order_number: number | null;
  citation: string | null;
  html_url: string;
  agency_names: string[];
};

export type AgencyDetail = {
  toptier_code: string;
  name: string;
  abbreviation: string | null;
  branch: Branch;
  branch_note: string | null;
  mission: string | null;
  website: string | null;
  congressional_justification_url: string | null;
  subtier_agency_count: number | null;
  usaspending_url: string | null;
  budget_years: BudgetYear[];
  periods_fiscal_year: number | null;
  periods: { period: number; cumulative_obligated: string | null }[];
  subcomponent_fiscal_year: number | null;
  subcomponents: {
    slug: string;
    name: string;
    obligations: string | null;
    outlays: string | null;
    budgetary_resources: string | null;
  }[];
  federal_register_agency: FrAgencyRef | null;
  federal_register_link_note: string | null;
  federal_register_children: FrAgencyRef[];
  recent_documents: DocumentListItem[];
};

export type DocumentList = {
  loaded: boolean;
  total: number;
  limit: number;
  offset: number;
  kinds: FacetCount[];
  documents: DocumentListItem[];
};

export type DocumentDetail = DocumentListItem & {
  comments_close_on: string | null;
  presidential_document_number: string | null;
  proclamation_number: string | null;
  pdf_url: string | null;
  president_name: string | null;
  correction_of: string | null;
  corrections: string[];
  docket_ids: string[];
  regulation_id_numbers: string[];
  significant: boolean | null;
  action: string | null;
  abstract: string | null;
  agencies: FrAgencyRef[];
};

export type NominationListItem = {
  congress: number;
  citation: string;
  description: string | null;
  organization: string | null;
  received_date: string | null;
  latest_action_date: string | null;
  latest_action_text: string | null;
  status: NominationStatus;
  nominee_count: number;
};

export type NominationList = {
  loaded: boolean;
  total: number;
  limit: number;
  offset: number;
  statuses: FacetCount[];
  nominations: NominationListItem[];
};

export type NominationDetail = NominationListItem & {
  number: number;
  part_number: string;
  authority_date: string | null;
  is_privileged: boolean | null;
  is_list: boolean | null;
  executive_calendar_number: string | null;
  congress_gov_url: string;
  positions: {
    ordinal: number;
    position_title: string | null;
    organization: string | null;
    division: string | null;
    intro_text: string | null;
    nominee_count: number | null;
    nominee: {
      name: string;
      state: string | null;
      predecessor_name: string | null;
      effective_date: string | null;
    } | null;
  }[];
  actions: {
    action_date: string | null;
    action_code: string | null;
    action_type: string | null;
    text: string;
  }[];
};

export type CompilationList = {
  loaded: boolean;
  total: number;
  limit: number;
  offset: number;
  checkpoint: string | null;
  packages: {
    package_id: string;
    title: string | null;
    doc_class: string | null;
    date_issued: string | null;
    last_modified: string;
    govinfo_url: string;
  }[];
};
