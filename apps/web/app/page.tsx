import {
  ArrowRight,
  BadgeCheck,
  FileText,
  MessageSquare,
  Search,
  ShieldCheck,
  Sparkles,
  Target,
} from "lucide-react";
import Link from "next/link";

const steps = [
  {
    icon: FileText,
    title: "Upload the resume you already have",
    body: "PDF or DOCX. We extract a structured profile with evidence links, and keep your original file byte-for-byte.",
  },
  {
    icon: MessageSquare,
    title: "Describe the job in plain English",
    body: "“Backend internships in Bengaluru, remote okay, 2027 graduate.” The assistant turns that into explicit filters you can see and edit.",
  },
  {
    icon: Search,
    title: "Get a short, verified shortlist",
    body: "Real listings from employer job boards, ranked against your skills and eligibility. Closed roles are excluded; unverifiable ones are labelled.",
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-dvh">
      <header className="border-b border-border">
        <div className="container-page flex h-16 items-center justify-between">
          <Link href="/" className="flex items-center gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-accent text-accent-fg">
              <Sparkles size={15} strokeWidth={2} />
            </span>
            <span className="text-[15px] font-semibold tracking-tight">AutoApply AI</span>
          </Link>
          <nav className="flex items-center gap-2">
            <Link
              href="/login"
              className="rounded-lg px-3 py-2 text-sm font-medium text-muted transition-colors hover:text-text"
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent px-3.5 text-sm font-medium text-accent-fg transition-opacity hover:opacity-90"
            >
              Get started <ArrowRight size={15} />
            </Link>
          </nav>
        </div>
      </header>

      <main>
        <section className="container-page grid items-center gap-12 py-16 md:grid-cols-[1.05fr_0.95fr] md:py-24">
          <div>
            <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-xs text-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-[var(--eligible)]" />
              Every listing traces to a real employer board
            </p>
            <h1 className="text-balance font-serif text-[2.7rem] leading-[1.05] tracking-tight sm:text-6xl">
              Find the roles you actually qualify for.
            </h1>
            <p className="mt-5 max-w-xl text-[15px] leading-relaxed text-muted sm:text-base">
              Most job search is a volume game. This is the opposite: a small, honest
              shortlist ranked against your real experience, education and skills — with
              the reasoning shown, and no invented listings.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link
                href="/register"
                className="inline-flex h-11 items-center gap-2 rounded-lg bg-accent px-5 text-sm font-medium text-accent-fg transition-opacity hover:opacity-90"
              >
                Start with your resume <ArrowRight size={16} />
              </Link>
              <Link
                href="/login"
                className="inline-flex h-11 items-center rounded-lg border border-border bg-surface px-4 text-sm font-medium transition-colors hover:bg-surface-2"
              >
                I already have an account
              </Link>
            </div>
            <p className="mt-4 text-xs text-muted">
              No automatic applications. No emails sent on your behalf. You stay in control.
            </p>
          </div>

          <ProductPreview />
        </section>

        <section className="border-y border-border bg-surface">
          <div className="container-page grid gap-8 py-14 sm:grid-cols-3">
            <Claim
              icon={BadgeCheck}
              title="Verified, or labelled"
              body="A live employer board is an authoritative signal. Anything we cannot confirm is marked unverified — never quietly presented as open."
            />
            <Claim
              icon={Target}
              title="Ranked, not dumped"
              body="Deterministic scoring across skills, experience, education, location and role type. The same inputs always produce the same score."
            />
            <Claim
              icon={ShieldCheck}
              title="Your facts only"
              body="Your resume stays your resume. Nothing is added to it that you did not write, and every change is shown before it is made."
            />
          </div>
        </section>

        <section className="container-page py-16 md:py-20">
          <h2 className="font-serif text-3xl tracking-tight">Three steps, no busywork</h2>
          <div className="mt-8 grid gap-4 md:grid-cols-3">
            {steps.map(({ icon: Icon, title, body }, index) => (
              <div key={title} className="surface-card p-5">
                <div className="flex items-center justify-between">
                  <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent-soft text-accent">
                    <Icon size={17} strokeWidth={1.7} />
                  </span>
                  <span className="font-serif text-2xl text-muted/50">0{index + 1}</span>
                </div>
                <h3 className="mt-4 text-sm font-semibold">{title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-muted">{body}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="border-t border-border bg-surface">
          <div className="container-page grid gap-8 py-14 md:grid-cols-[1fr_1.2fr] md:items-center">
            <h2 className="font-serif text-3xl leading-tight tracking-tight">
              About our coverage — said plainly
            </h2>
            <div className="space-y-3 text-sm leading-relaxed text-muted">
              <p>
                Greenhouse, Lever and Ashby do not offer a global job search. We track a
                curated registry of employer boards and read them directly, plus a small
                number of public aggregator feeds.
              </p>
              <p>
                That means coverage is real but partial. A niche search can legitimately
                return nothing, and we will say so instead of padding the page or
                inventing results.
              </p>
            </div>
          </div>
        </section>

        <section className="container-page py-16 text-center md:py-20">
          <h2 className="text-balance font-serif text-3xl tracking-tight sm:text-4xl">
            A calmer way to look for work.
          </h2>
          <p className="mx-auto mt-3 max-w-md text-sm text-muted">
            Create an account, upload your resume, and ask for what you want.
          </p>
          <Link
            href="/register"
            className="mt-6 inline-flex h-11 items-center gap-2 rounded-lg bg-accent px-5 text-sm font-medium text-accent-fg transition-opacity hover:opacity-90"
          >
            Create your account <ArrowRight size={16} />
          </Link>
        </section>
      </main>

      <footer className="border-t border-border">
        <div className="container-page flex flex-col items-center justify-between gap-3 py-6 text-xs text-muted sm:flex-row">
          <span>AutoApply AI · Phase 1</span>
          <span>Real listings only. No auto-applying, ever.</span>
        </div>
      </footer>
    </div>
  );
}

function Claim({
  icon: Icon,
  title,
  body,
}: {
  icon: typeof BadgeCheck;
  title: string;
  body: string;
}) {
  return (
    <div>
      <Icon size={18} strokeWidth={1.7} className="text-accent" />
      <h3 className="mt-3 text-sm font-semibold">{title}</h3>
      <p className="mt-1.5 text-sm leading-relaxed text-muted">{body}</p>
    </div>
  );
}

function ProductPreview() {
  return (
    <div className="relative">
      <div className="surface-card overflow-hidden shadow-sm">
        <div className="flex items-center justify-between border-b border-border px-4 py-2.5">
          <span className="text-xs font-medium text-muted">Assistant</span>
          <span className="text-[11px] text-muted">understanding</span>
        </div>
        <div className="grid gap-0 sm:grid-cols-[1.15fr_0.85fr]">
          <div className="space-y-3 border-b border-border p-4 sm:border-b-0 sm:border-r">
            <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-accent px-3 py-2 text-xs text-accent-fg">
              backend internships in Bengaluru, remote okay
            </div>
            <div className="max-w-[92%] rounded-2xl rounded-bl-sm bg-surface-2 px-3 py-2 text-xs leading-relaxed text-text">
              Understood. Internships only, backend roles, Bengaluru — I&apos;ll widen to
              India rather than swap continents if the city is thin.
            </div>
            <div className="surface-card p-3">
              <div className="flex items-start gap-3">
                <div className="flex h-8 w-8 items-center justify-center rounded-md bg-surface-2 text-[10px] font-semibold text-muted">
                  HR
                </div>
                <div className="min-w-0">
                  <p className="truncate text-xs font-semibold">
                    Software Development Engineer Intern
                  </p>
                  <p className="text-[11px] text-muted">Bengaluru · Internship</p>
                  <p className="mt-1 inline-flex items-center gap-1 text-[10px] text-[var(--eligible)]">
                    <span className="h-1 w-1 rounded-full bg-[var(--eligible)]" />
                    verified 4m ago · Greenhouse
                  </p>
                </div>
              </div>
            </div>
          </div>
          <div className="space-y-2.5 p-4">
            <p className="text-[11px] font-medium uppercase tracking-wide text-muted">
              Filters
            </p>
            {[
              ["Role", "Backend engineer"],
              ["Type", "Internship"],
              ["Location", "Bengaluru"],
              ["Eligibility", "2027 graduates"],
            ].map(([group, value]) => (
              <div key={group}>
                <p className="text-[10px] uppercase tracking-wide text-muted/70">{group}</p>
                <span className="mt-0.5 inline-flex rounded-full border border-border bg-surface px-2 py-0.5 text-[11px]">
                  {value}
                </span>
              </div>
            ))}
            <div className="mt-3 rounded-lg border border-dashed border-border px-2.5 py-2 text-[10px] leading-relaxed text-muted">
              Filters are extracted from your words — and editable, always.
            </div>
          </div>
        </div>
      </div>
      <p className="mt-2 text-center text-[10px] text-muted">Example view, illustrative only</p>
    </div>
  );
}
