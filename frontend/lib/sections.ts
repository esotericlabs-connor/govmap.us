/**
 * The one registry of GovMap's sections. The menu and the search box's
 * "jump to" shortcuts both read it, so a destination is never live in one place
 * and missing (or invented) in another. Only mark a section "live" once its
 * page serves real data; planned sections point at the About coverage list.
 *
 * Kept import-free with erasable-only TypeScript so tests/sections.test.mjs can
 * load it directly under Node.
 */

export type SectionAvailability = "live" | "planned";
export type SectionGroup = "workspace" | "project";
export type NavigationGroup = "explore" | "congress" | "executive" | "judicial" | "elections" | "project" | "planned";

export type Section = {
  id: string;
  label: string;
  href: string;
  description: string;
  keywords: readonly string[];
  group: SectionGroup;
  navigationGroup: NavigationGroup;
  availability: SectionAvailability;
};

export const SECTIONS: readonly Section[] = [
  {
    id: "overview",
    navigationGroup: "explore",
    label: "Federal overview",
    href: "/",
    description: "All three federal branches at a glance",
    keywords: ["overview", "dashboard", "home", "federal", "branches", "summary", "at a glance"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "map",
    navigationGroup: "explore",
    label: "Congress map",
    href: "/map",
    description: "Every House and Senate seat, by district",
    keywords: ["map", "district", "seats", "house", "senate", "congress", "find my rep"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "members",
    navigationGroup: "congress",
    label: "Members of Congress",
    href: "/members",
    description: "All currently serving representatives and senators",
    keywords: ["members", "representatives", "reps", "senators", "legislators", "congressmen", "people"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "bills",
    navigationGroup: "congress",
    label: "Bills & resolutions",
    href: "/bills",
    description: "The most recently active legislation",
    keywords: ["bills", "legislation", "resolutions", "acts", "recent"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "laws",
    navigationGroup: "congress",
    label: "Recently enacted laws",
    href: "/bills?status=became-law",
    description: "Bills that became law, newest action first",
    keywords: ["laws", "enacted", "became law", "public law", "signed", "passed", "new laws"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "votes",
    navigationGroup: "congress",
    label: "Roll-call votes",
    href: "/votes",
    description: "Recent House and Senate floor votes",
    keywords: ["votes", "roll call", "roll-call", "yeas", "nays", "floor votes"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "elections",
    navigationGroup: "elections",
    label: "Elections",
    href: "/elections",
    description: "FEC-registered candidates by federal race; results are not integrated",
    keywords: ["elections", "midterms", "candidates", "FEC", "race", "ballot", "members-elect", "incoming", "120th"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "money",
    navigationGroup: "elections",
    label: "Campaign money",
    href: "/money",
    description: "FEC candidate financial summaries by office and area",
    keywords: ["campaign", "money", "contributions", "donors", "fec", "finance", "fundraising"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "accountability",
    navigationGroup: "congress",
    label: "Accountability",
    href: "/accountability",
    description: "Sourced misconduct records and their outcomes",
    keywords: ["accountability", "misconduct", "ethics", "investigations", "allegations", "censure", "expulsion"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "executive",
    navigationGroup: "executive",
    label: "Executive · White House & agencies",
    href: "/executive",
    description: "Federal agencies, their budgets and what they publish",
    keywords: ["executive", "white house", "president", "agencies", "agency", "departments", "budget", "spending", "usaspending"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "presidential-documents",
    navigationGroup: "executive",
    label: "Presidential documents & rules",
    href: "/executive/documents",
    description: "Executive orders, proclamations and agency rules from the Federal Register",
    keywords: ["executive orders", "proclamations", "memoranda", "federal register", "rules", "regulations", "proposed rules"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "nominations",
    navigationGroup: "executive",
    label: "Senate nominations",
    href: "/executive/nominations",
    description: "Civilian nominations before the Senate this Congress",
    keywords: ["nominations", "nominees", "appointments", "confirmations", "confirmed", "cabinet", "ambassadors"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "judicial",
    navigationGroup: "judicial",
    label: "Judicial · Federal courts",
    href: "/judicial",
    description: "Federal judges, courts, vacancies and opinions at a glance",
    keywords: ["judicial", "judiciary", "courts", "federal courts", "court of appeals", "district court", "circuit"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "judges",
    navigationGroup: "judicial",
    label: "Federal judges",
    href: "/judicial/judges",
    description: "Article III judges and their service, from the Federal Judicial Center",
    keywords: ["judges", "fjc", "appointed", "senior status", "chief judge", "biographical directory"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "judicial-vacancies",
    navigationGroup: "judicial",
    label: "Judicial vacancies",
    href: "/judicial/vacancies",
    description: "Empty and upcoming federal judgeships, as U.S. Courts reports them",
    keywords: ["vacancies", "judgeships", "judicial emergencies", "open seats", "uscourts"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "judicial-nominations",
    navigationGroup: "judicial",
    label: "Judicial nominations",
    href: "/judicial/nominations",
    description: "Nominations to the federal courts this Congress",
    keywords: ["nominations", "judicial nominees", "nominees", "confirmations", "senate judiciary"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "court-opinions",
    navigationGroup: "judicial",
    label: "Court opinions",
    href: "/judicial/opinions",
    description: "Recent federal court opinions published on GovInfo",
    keywords: ["opinions", "decisions", "rulings", "cases", "govinfo"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "supreme-court",
    navigationGroup: "judicial",
    label: "Supreme Court",
    href: "/judicial/supreme-court",
    description: "Slip opinions by term and the sitting Justices",
    keywords: ["supreme court", "scotus", "justices", "slip opinions"],
    group: "workspace",
    availability: "live",
  },
  {
    id: "about",
    navigationGroup: "project",
    label: "About GovMap",
    href: "/about",
    description: "Mission, coverage and data sources",
    keywords: ["about", "mission", "coverage", "roadmap", "sources"],
    group: "project",
    availability: "live",
  },
  {
    id: "status",
    navigationGroup: "project",
    label: "Data pipeline status",
    href: "/status",
    description: "Every data source and when it last refreshed",
    keywords: ["status", "data sources", "pipeline", "freshness", "updated", "uptime", "health"],
    group: "project",
    availability: "live",
  },
  {
    id: "security",
    navigationGroup: "project",
    label: "Security & transparency",
    href: "/security",
    description: "Open source, public data and how we protect it",
    keywords: ["security", "transparency", "open source", "vulnerability"],
    group: "project",
    availability: "live",
  },
  {
    id: "privacy",
    navigationGroup: "project",
    label: "Privacy",
    href: "/privacy",
    description: "What GovMap stores and why",
    keywords: ["privacy", "data", "cookies"],
    group: "project",
    availability: "live",
  },
  {
    id: "support",
    navigationGroup: "project",
    label: "Support the project",
    href: "/support",
    description: "Help keep GovMap free and independent",
    keywords: ["support", "donate", "sponsor", "contribute", "ko-fi"],
    group: "project",
    availability: "live",
  },
];

export const NAVIGATION_GROUPS: readonly { id: Exclude<NavigationGroup, "planned">; label: string }[] = [
  { id: "explore", label: "Explore government" },
  { id: "congress", label: "Congress & legislation" },
  { id: "executive", label: "White House & agencies" },
  { id: "judicial", label: "Federal courts" },
  { id: "elections", label: "Elections & campaign money" },
  { id: "project", label: "Sources & GovMap" },
];

function belongsToPath(pathname: string, root: string): boolean {
  return root === "/" ? pathname === "/" : pathname === root || pathname.startsWith(`${root}/`);
}

export function isWorkspacePath(pathname: string): boolean {
  return belongsToPath(pathname, "/status") || belongsToPath(pathname, "/committees") ||
    SECTIONS.some((section) => section.group === "workspace" &&
      section.availability === "live" && belongsToPath(pathname, section.href.split("?")[0]));
}

/** Query-specific destinations, such as enacted laws, outrank their parent page. */
export function activeSectionId(
  pathname: string,
  search: { get(name: string): string | null },
): string | null {
  let best: { id: string; score: number } | null = null;
  for (const section of SECTIONS) {
    if (section.availability !== "live") continue;
    const [path, query] = section.href.split("?");
    let score: number;
    if (query !== undefined) {
      let matches = pathname === path;
      new URLSearchParams(query).forEach((value, key) => {
        if (search.get(key) !== value) matches = false;
      });
      if (!matches) continue;
      score = path.length + 1000;
    } else if (belongsToPath(pathname, path)) {
      score = path.length;
    } else {
      continue;
    }
    if (!best || score > best.score) best = { id: section.id, score };
  }
  return best?.id ?? null;
}

export function normalizeQuery(query: string): string {
  return query.toLowerCase().replace(/\s+/g, " ").trim();
}

// 2 when a token starts a word of the haystack, 1 when it appears inside one, 0 otherwise.
function tokenScore(token: string, haystack: string): number {
  if (haystack.startsWith(token) || haystack.includes(` ${token}`)) return 2;
  return haystack.includes(token) ? 1 : 0;
}

/**
 * Sections for a search query. An empty query returns the live workspace
 * shortcuts in registry order. Otherwise every query word must match the
 * label, a keyword or the description. Live sections always come before
 * planned ones, so a shortcut leads somewhere that works today; within each,
 * label matches outrank keyword matches, which outrank description matches.
 */
export function matchSections(query: string, limit = 5, sections: readonly Section[] = SECTIONS): Section[] {
  const q = normalizeQuery(query);
  if (!q) {
    return sections
      .filter((s) => s.group === "workspace" && s.availability === "live")
      .slice(0, limit);
  }
  const tokens = q.split(" ");
  const ranked: { section: Section; live: number; score: number; order: number }[] = [];
  sections.forEach((section, order) => {
    const label = section.label.toLowerCase();
    const keywords = section.keywords.join(" | ").toLowerCase();
    const description = section.description.toLowerCase();
    let score = 0;
    for (const token of tokens) {
      const best = Math.max(
        tokenScore(token, label) * 3,
        tokenScore(token, keywords) * 2,
        tokenScore(token, description),
      );
      if (best === 0) return;
      score += best;
    }
    ranked.push({ section, live: section.availability === "live" ? 1 : 0, score, order });
  });
  ranked.sort((a, b) => b.live - a.live || b.score - a.score || a.order - b.order);
  return ranked.slice(0, limit).map((r) => r.section);
}
