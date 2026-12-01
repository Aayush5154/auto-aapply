import Link from "next/link";
import { Sparkles } from "lucide-react";
import type { ReactNode } from "react";

export function AuthLayout({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
  footer: ReactNode;
}) {
  return (
    <div className="grid min-h-dvh md:grid-cols-2">
      <div className="flex flex-col px-6 py-8 sm:px-10 md:px-14">
        <Link href="/" className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-accent text-accent-fg">
            <Sparkles size={15} strokeWidth={2} />
          </span>
          <span className="text-[15px] font-semibold tracking-tight">AutoApply AI</span>
        </Link>

        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-12">
          <h1 className="font-serif text-3xl tracking-tight">{title}</h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">{subtitle}</p>
          <div className="mt-7">{children}</div>
          <div className="mt-6 text-sm text-muted">{footer}</div>
        </div>
      </div>

      <aside className="relative hidden overflow-hidden border-l border-border bg-surface md:block">
        <div className="absolute inset-0 opacity-[0.55] [background-image:radial-gradient(var(--border)_1px,transparent_1px)] [background-size:22px_22px]" />
        <div className="relative flex h-full flex-col justify-center gap-6 px-14">
          <blockquote className="font-serif text-2xl leading-snug tracking-tight">
            “A shortlist you can defend in an interview is worth more than two hundred
            tabs you will never open.”
          </blockquote>
          <div className="surface-card max-w-sm p-4">
            <p className="text-xs font-medium uppercase tracking-wide text-muted">
              What this is not
            </p>
            <ul className="mt-2 space-y-1.5 text-sm text-muted">
              <li>Not an auto-applier, and never sends email for you.</li>
              <li>Not a feed of invented or scraped-and-guessed listings.</li>
              <li>Not a rewrite that invents experience you do not have.</li>
            </ul>
          </div>
        </div>
      </aside>
    </div>
  );
}
