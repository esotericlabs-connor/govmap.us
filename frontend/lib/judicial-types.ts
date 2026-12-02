// Response shapes for /api/judicial/*. Dates arrive as ISO strings; see
// backend/app/schemas/judicial.py.

import type { FacetCount, NominationStatus, SourceCoverage } from "@/lib/executive-types";

export type ServiceStatus = "active" | "senior" | "former";
export type CourtKind = "appellate" | "district" | "bankruptcy" | "national";
export type VacancyKind = "current" | "future" | "emergency" | "confirmation";

export type CourtRef = {
  code: string;
  name: string;
  kind: CourtKind;
  circuit: string;
  state: string | null;
};

export type JudgeListItem = {
  nid: number;
  name: string;
  birth_year: number | null;
  death_year: number | null;
  court_name: string;
  court: CourtRef | null;
  appointing_president: string | null;
  commission_date: string | null;
  status: ServiceStatus;
};

export type JudgeList = {
  loaded: boolean;
  total: number;
  limit: number;
  offset: number;
  statuses: FacetCount[];
  judges: JudgeListItem[];
};

export type JudicialService = {
  sequence: number;
  court_type: string;
  court_name: string;
  court: CourtRef | null;
  appointment_title: string | null;
  appointing_president: string | null;
  /** The appointing president's party, never the judge's own. */
  appointing_party: string | null;
  reappointing_president: string | null;
  reappointing_party: string | null;
  aba_rating: string | null;
  recess_appointment_date: string | null;
  nomination_date: string | null;
  committee_referral_date: string | null;
  hearing_date: string | null;
  committee_action: string | null;
  committee_action_date: string | null;
  senate_vote_type: string | null;
  ayes_nays: string | null;
  confirmation_date: string | null;
  commission_date: string | null;
  chief_judge_years: string[];
  senior_status_date: string | null;
  termination: string | null;
  termination_date: string | null;
  status: ServiceStatus;
};

export type JudgeDetail = {
  nid: number;
  name: string;
  birth_year: number | null;
  birth_year_approximate: boolean;
  death_year: number | null;
  fjc_url: string;
  services: JudicialService[];
};

export type CourtListItem = CourtRef & {
  active_judges: number;
  senior_judges: number;
  current_vacancies: number;
  future_vacancies: number;
  emergencies: number;
  opinion_packages: number;
  territorial: boolean;
};

export type CourtList = {
  judges_loaded: boolean;
  vacancies_loaded: boolean;
  opinions_loaded: boolean;
  courts: CourtListItem[];
};

export type Vacancy = {
  kind: VacancyKind;
  ordinal: number;
  court_index: string;
  circuit: string | null;
  court: CourtRef | null;
  incumbent: string | null;
  reason: string | null;
  notice_date: string | null;
  opening_date: string | null;
  /** The published text when the date is a placeholder such as "TBD". */
  opening_date_text: string | null;
  nominee: string | null;
  nomination_date: string | null;
  confirmation_date: string | null;
  days_pending: number | null;
  weighted: number | null;
  adjusted: number | null;
};

export type VacancyReport = {
  kind: VacancyKind;
  congress: number | null;
  as_of: string;
  stale: boolean;
  published_total: number;
  nominees_pending: number | null;
  source_url: string;
};

export type VacancyList = {
  loaded: boolean;
  report: VacancyReport | null;
  total: number;
  vacancies: Vacancy[];
};

export type CourtOpinion = {
  package_id: string;
  court: CourtRef | null;
  court_code: string;
  case_number: string;
  title: string | null;
  date_issued: string | null;
  last_modified: string;
  govinfo_url: string;
};

export type CourtDetail = {
  court: CourtRef;
  territorial: boolean;
  judges_loaded: boolean;
  judges: JudgeListItem[];
  vacancies: Vacancy[];
  recent_opinions: CourtOpinion[];
};

export type JudicialNomination = {
  congress: number;
  citation: string;
  description: string | null;
  received_date: string | null;
  latest_action_date: string | null;
  latest_action_text: string | null;
  /** Congress.gov status; confirmation is not the start of service. */
  status: NominationStatus;
  congress_gov_url: string;
  fjc_nid: number | null;
  fjc_sequence: number | null;
  fjc_commission_date: string | null;
};

export type JudicialNominationList = {
  loaded: boolean;
  congress: number;
  total: number;
  limit: number;
  offset: number;
  statuses: FacetCount[];
  nominations: JudicialNomination[];
};

export type CourtOpinionList = {
  loaded: boolean;
  checkpoint: string | null;
  backlog_days: number | null;
  retention_days: number;
  total: number;
  limit: number;
  offset: number;
  court_kinds: FacetCount[];
  packages: CourtOpinion[];
};

export type CourtOpinionTrend = {
  loaded: boolean;
  unit: "case packages by date issued";
  since: string;
  days: { day: string; count: number }[];
};

export type SupremeCourtOpinion = {
  term: number;
  r_number: number;
  decided: string;
  docket: string;
  case_name: string;
  author_code: string | null;
  citation: string | null;
  pdf_url: string;
  /** Text the Court publishes with the opinion link; not a GovMap summary. */
  holding: string | null;
};

export type SupremeCourtList = {
  loaded: boolean;
  term: number | null;
  terms: number[];
  opinions: SupremeCourtOpinion[];
};

export type JudicialOverview = {
  generated_at: string;
  judges_loaded: boolean;
  judges_total: number;
  sitting_by_status: FacetCount[];
  unlinked_sitting_services: number;
  vacancy_reports: { kind: VacancyKind; as_of: string; stale: boolean; published_total: number }[];
  nominations_congress: number;
  nominations_by_status: FacetCount[];
  opinion_packages: number;
  opinions_checkpoint: string | null;
  supreme_court_term: number | null;
  supreme_court_opinions: number;
  sources: SourceCoverage[];
};
