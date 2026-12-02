import Link from "next/link";
import type { ReactNode } from "react";

import { BannerCard, PageBanner } from "@/components/PageBanner";
import { SiteFooter } from "@/components/SiteFooter";
import { siteConfig } from "@/lib/site-config";

export const metadata = {
  title: "About",
  description:
    "Why GovMap exists, what it covers today, and where it's going — from city council to Congress.",
};

type Coverage = {
  name: string;
  status: "live" | "planned";
  what: string;
};

// Only mark a layer "live" once its data is actually served by the app.
const FEDERAL: Coverage[] = [
  {
    name: "Legislative · Congress",
    status: "live",
    what:
      "Every member of the House and Senate, the bills they sponsor, how they vote, the committees they sit on, and where their campaign money comes from. Find yours by ZIP code.",
  },
  {
    name: "Executive · The White House & agencies",
    status: "live",
    what:
      "Every federal agency's budget and spending from USAspending, executive orders and other presidential documents, agency rules from the Federal Register, the Compilation of Presidential Documents, and Senate nominations. Who leads each agency is not included yet, because no official machine-readable roster exists.",
  },
  {
    name: "Judicial · The federal courts",
    status: "live",
    what:
      "Every Article III judge and their service from the Federal Judicial Center, the courts they sit on, judicial vacancies and confirmations as published by U.S. Courts, judicial nominations, recent opinions from GovInfo, and Supreme Court slip opinions. Magistrate and bankruptcy judges, authorized judgeship counts, and opinion text are not included yet; GovMap publishes no legal summaries.",
  },
];

// Dashboards that deepen the live Congress layer.
const CONGRESS_NEXT: Coverage[] = [
  {
    name: "Elections",
    status: "live",
    what:
      "A current-cycle catalog of FEC-registered candidates and events from the FEC Election Dates calendar category, including party conventions. State ballot qualification, official results, members-elect, and the incoming Congress are not integrated yet.",
  },
  {
    name: "Campaign money",
    status: "live",
    what:
      "FEC candidate-level financial summaries by office, state, district and report-through date. Donor-location rankings, reconciled individual receipts, and independent spending are not integrated yet.",
  },
  {
    name: "Accountability",
    status: "live",
    what:
      "GovTrack's documented misconduct cases for members of Congress and their recorded outcomes, matched by GovTrack ID to official Bioguide IDs. Records that cannot be matched or reconciled across source revisions are withheld and counted, not guessed.",
  },
];

const BEYOND: Coverage[] = [
  {
    name: "State government",
    status: "planned",
    what:
      "Your governor, your state legislators, the bills moving through your statehouse, and how your state lawmakers vote.",
  },
  {
    name: "Local government",
    status: "planned",
    what:
      "City councils, county boards and the local offices that decide your roads, schools, zoning and taxes — the government closest to you.",
  },
];

const PRINCIPLES: { title: string; body: string }[] = [
  {
    title: "Nonpartisan, above all",
    body: "No party, no candidate, no cause. Every official is shown the same way, with the same data.",
  },
  {
    title: "Records, not opinions",
    body: "No editorializing and no spin. Every fact links back to the official source it came from.",
  },
  {
    title: "No AI-written content",
    body: "Bill summaries come from the Congressional Research Service, Congress's own nonpartisan researchers. We don't generate or rewrite them.",
  },
  {
    title: "Plain English",
    body: "Clear labels instead of legislative jargon, so anyone can follow what's happening.",
  },
  {
    title: "Built for your phone",
    body: "Govmap is designed as mobile-first, so you can access the same information on your phone as on your computer's web browser.",
  },
  {
    title: "Open by default",
    body: "The code and the methods are public. Anyone can see exactly how the data is gathered and shown.",
  },
];

const SOURCES: { name: string; use: string }[] = [
  { name: "Congress.gov (Library of Congress)", use: "Bills, actions, cosponsors, committee meetings and nominations" },
  { name: "Congressional Research Service", use: "Official bill summaries" },
  { name: "GovInfo (U.S. Government Publishing Office)", use: "Full bill text, the Compilation of Presidential Documents and federal court opinions" },
  { name: "Federal Register (Office of the Federal Register)", use: "Executive orders, presidential documents and agency rules" },
  { name: "USAspending.gov (U.S. Treasury)", use: "Federal agencies and their budgets" },
  { name: "Federal Judicial Center", use: "Article III judges and their service history" },
  { name: "United States Courts (Administrative Office)", use: "Judicial vacancies, future vacancies, emergencies and confirmations" },
  { name: "Supreme Court of the United States", use: "Slip opinions by term" },
  { name: "Clerk of the House & U.S. Senate", use: "Roll-call votes" },
  { name: "Voteview (UCLA)", use: "Backup source for Senate roll-call votes" },
  { name: "Federal Election Commission", use: "Candidate registrations, federal election dates, campaign finance and itemized contributions" },
  { name: "unitedstates/congress-legislators", use: "Current and historical member records, committee records and the GovTrack-to-Bioguide ID crosswalk" },
  { name: "GovTrack.us", use: "Documented misconduct cases for members of Congress and their recorded outcomes" },
  { name: "HUD USPS ZIP crosswalk", use: "Matching your ZIP code to your district" },
];

const linkClass = "font-semibold text-govblue-600 hover:underline";

function StatusBadge({ status }: { status: Coverage["status"] }) {
  return status === "live" ? (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
      <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
      Live now
    </span>
  ) : (
    <span className="inline-flex rounded-full bg-slate-warm-100 px-2.5 py-0.5 text-xs font-semibold text-slate-warm-600">
      Planned
    </span>
  );
}

function CoverageCard({ item }: { item: Coverage }) {
  return (
    <div className="flex h-full flex-col rounded-2xl border border-slate-warm-200 bg-white p-6 shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-display text-lg font-bold text-govnavy">{item.name}</h3>
        <StatusBadge status={item.status} />
      </div>
      <p className="mt-3 leading-relaxed text-slate-warm-600">{item.what}</p>
    </div>
  );
}

function SectionHeading({
  eyebrow,
  title,
  children,
}: {
  eyebrow: string;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="max-w-3xl">
      <p className="text-sm font-semibold uppercase tracking-wider text-govblue-600">{eyebrow}</p>
      <h2 className="mt-2 font-display text-3xl font-bold tracking-tight text-govnavy sm:text-4xl">
        {title}
      </h2>
      {children && <div className="mt-4 text-lg leading-relaxed text-slate-warm-600">{children}</div>}
    </div>
  );
}

export default function AboutPage() {
  return (
    <>
      <main className="bg-white">
        <PageBanner eyebrow="About GovMap" title={siteConfig.tagline}>
          <p>
            GovMap is a free, open-source, nonpartisan civic tool to understand who governs 
            you — every branch, every level, in one place. Real public records, always 
            sourced and verified. No ads, no bias, no spin.
          </p>
        </PageBanner>

        {/* Mission + ambition */}
        <section className="mx-auto max-w-6xl px-6 py-20 sm:py-24">
          <div className="grid gap-12 lg:grid-cols-5">
            <div className="lg:col-span-3">
              <SectionHeading eyebrow="Why we built it" title="Everyone deserves to know their government.">
                <p>
                  The information about who represents you, and what they do with
                  that power, is public — but it&apos;s scattered across dozens of
                  government websites, each with its own formats, rough UI, jargon and dead
                  ends. Most people never find it, so most people never care to look.
                </p>
                <p className="mt-4">
                  GovMap aggregates those official records together, connects them, and
                  presents them in a way so that anyone can find what they are looking for 
                  in a minute on their computer or phone. When facts are easy to see, 
                  it&apos;s easier to take part.
                </p>
              </SectionHeading>
            </div>
            <BannerCard className="lg:col-span-2">
              <p className="text-sm font-semibold uppercase tracking-wider text-white/60">
                The ambition
              </p>
              <p className="mt-3 font-display text-2xl font-bold leading-snug">
                To make government data transparent, accountable and accessible to everyone.
              </p>
              <p className="mt-4 leading-relaxed text-white/80">
                Every official who represents you, their campaign contributions,
                their conduct, every vote they cast, and every law as it moves 
                from a proposal, through signature or veto, to any challenge in
                court — all from one place. 
              </p>
            </BannerCard>
          </div>
        </section>

        {/* Coverage — the "Planned" menu and search entries link here. */}
        <section id="coverage" className="scroll-mt-20 bg-slate-warm-50">
          <div className="mx-auto max-w-6xl px-6 py-20 sm:py-24">
            <SectionHeading
              eyebrow="How GovMap covers government"
              title="All three branches, at every level."
            >
              <p>
                We&apos;re building GovMap in verified slices. Live means a
                specific feature is available with its sources and limits shown —
                not that every office, jurisdiction or result is covered.
                Here&apos;s exactly what&apos;s live today and what&apos;s coming
                next.
              </p>
            </SectionHeading>

            <h3 className="mt-12 text-sm font-semibold uppercase tracking-wider text-slate-warm-500">
              Federal government
            </h3>
            <div className="mt-4 grid gap-6 md:grid-cols-3">
              {FEDERAL.map((item) => (
                <CoverageCard key={item.name} item={item} />
              ))}
            </div>

            <h3 className="mt-12 text-sm font-semibold uppercase tracking-wider text-slate-warm-500">
              Deeper into Congress
            </h3>
            <div className="mt-4 grid gap-6 md:grid-cols-3">
              {CONGRESS_NEXT.map((item) => (
                <CoverageCard key={item.name} item={item} />
              ))}
            </div>

            <h3 className="mt-12 text-sm font-semibold uppercase tracking-wider text-slate-warm-500">
              Closer to home
            </h3>
            <div className="mt-4 grid gap-6 md:grid-cols-2">
              {BEYOND.map((item) => (
                <CoverageCard key={item.name} item={item} />
              ))}
            </div>

            <BannerCard className="mt-12">
              <div className="flex flex-col gap-6 sm:flex-row sm:items-center sm:justify-between">
                <div className="max-w-2xl">
                  <h3 className="font-display text-xl font-bold">
                    The full life of a law, in one view
                  </h3>
                  <p className="mt-2 leading-relaxed text-white/80">
                    Our signature goal is a single timeline that follows a bill from
                    introduction in Congress, through the President&apos;s signature
                    or veto, to any judicial challenge — connecting all three
                    branches the way they actually work together.
                  </p>
                </div>
                <Link
                  href="/map"
                  className="shrink-0 self-start rounded-full bg-white px-6 py-3 font-semibold text-govnavy shadow-lg transition-transform duration-200 hover:-translate-y-0.5 sm:self-center"
                >
                  Explore the map →
                </Link>
              </div>
            </BannerCard>
          </div>
        </section>

        {/* Principles */}
        <section className="mx-auto max-w-6xl px-6 py-20 sm:py-24">
          <SectionHeading eyebrow="Our principles" title="Rules we don't bend." />
          <div className="mt-12 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {PRINCIPLES.map((p) => (
              <div key={p.title} className="rounded-2xl border border-slate-warm-200 p-6">
                <h3 className="font-display text-lg font-bold text-govnavy">{p.title}</h3>
                <p className="mt-2 leading-relaxed text-slate-warm-600">{p.body}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Sources */}
        <section className="bg-slate-warm-50">
          <div className="mx-auto max-w-6xl px-6 py-20 sm:py-24">
            <SectionHeading
              eyebrow="Where the data comes from"
              title="Official sources, linked every time."
            >
              <p>
                Everything GovMap shows today comes from these public sources. Each
                record links back to where it came from, so you can check it
                yourself.
              </p>
            </SectionHeading>
            <ul className="mt-10 grid gap-x-8 gap-y-5 sm:grid-cols-2">
              {SOURCES.map((s) => (
                <li key={s.name} className="border-l-2 border-govblue pl-4">
                  <p className="font-semibold text-govnavy">{s.name}</p>
                  <p className="text-sm text-slate-warm-600">{s.use}</p>
                </li>
              ))}
            </ul>
            <p className="mt-10 text-slate-warm-600">
              How we gather, check and protect this data is documented in the open —
              read our{" "}
              <Link href="/security" className={linkClass}>
                security &amp; transparency
              </Link>{" "}
              page or browse the{" "}
              <a href={siteConfig.githubUrl} target="_blank" rel="noreferrer" className={linkClass}>
                source code on GitHub
              </a>
              .
            </p>
          </div>
        </section>

        {/* Get involved */}
        <section className="mx-auto max-w-6xl px-6 py-20 sm:py-24">
          <div className="grid gap-6 md:grid-cols-2">
            <BannerCard>
              <h3 className="font-display text-xl font-bold">Keep GovMap independent</h3>
              <p className="mt-2 leading-relaxed text-white/80">
                GovMap runs on donations and grants from people and organizations who think this should exist. 
                No ads. No corporate or political funding. This should be obvious.
              </p>
              <Link
                href="/support"
                className="mt-6 inline-flex rounded-full bg-white px-5 py-2.5 text-sm font-semibold text-govnavy transition-transform duration-200 hover:-translate-y-0.5"
              >
                Support the project →
              </Link>
            </BannerCard>
            <div className="rounded-2xl border border-slate-warm-200 p-6 sm:p-8">
              <h3 className="font-display text-xl font-bold text-govnavy">Say hello</h3>
              <p className="mt-2 leading-relaxed text-slate-warm-600">
                Spotted something wrong, or want to help build it? Use{" "}
                <em>Report a problem</em> in the menu, open an issue on GitHub, or
                reach us directly.
              </p>
              <ul className="mt-4 space-y-2 text-sm">
                {siteConfig.contactEmail && (
                  <li>
                    <a href={`mailto:${siteConfig.contactEmail}`} className={linkClass}>
                      {siteConfig.contactEmail}
                    </a>
                  </li>
                )}
                {siteConfig.socialLinks.map((s) => (
                  <li key={s.label}>
                    <a href={s.href} target="_blank" rel="noreferrer" className={linkClass}>
                      {s.label}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
