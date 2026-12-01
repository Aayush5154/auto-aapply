"use client";

import {
  Bookmark,
  Compass,
  LogOut,
  MessageSquare,
  Sparkles,
  UserRound,
  Wand2,
  Menu,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { useAuth } from "./auth-provider";
import { ThemeToggle } from "./theme-provider";
import { cn } from "./ui";

const NAV = [
  { href: "/chat", label: "Assistant", icon: MessageSquare },
  { href: "/discover", label: "Discover", icon: Compass },
  { href: "/tailor", label: "Tailored", icon: Wand2 },
  { href: "/saved", label: "Saved", icon: Bookmark },
  { href: "/profile", label: "Profile", icon: UserRound },
];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav className="flex flex-col gap-1" aria-label="Primary">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-accent-soft text-accent"
                : "text-muted hover:bg-surface-2 hover:text-text",
            )}
          >
            <Icon size={17} strokeWidth={1.7} />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

function Brand() {
  return (
    <Link href="/chat" className="flex items-center gap-2 px-1">
      <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-accent text-accent-fg">
        <Sparkles size={15} strokeWidth={2} />
      </span>
      <span className="text-[15px] font-semibold tracking-tight">AutoApply</span>
    </Link>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { session, logout } = useAuth();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);

  async function signOut() {
    await logout();
    router.replace("/login");
  }

  return (
    <div className="flex min-h-dvh">
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r border-border bg-surface px-3 py-4 md:flex">
        <Brand />

        <div className="mt-6 flex-1">
          <NavLinks />
        </div>

        <div className="mt-auto space-y-3 border-t border-border pt-3">
          <div className="px-1">
            <p className="truncate text-sm font-medium text-text">
              {session?.user.full_name || session?.user.email}
            </p>
            <p className="truncate text-xs text-muted">{session?.user.email}</p>
          </div>
          <div className="flex items-center justify-between gap-2">
            <ThemeToggle />
            <button
              type="button"
              onClick={signOut}
              className="inline-flex h-9 items-center gap-2 rounded-lg px-2.5 text-sm text-muted transition-colors hover:bg-surface-2 hover:text-text"
            >
              <LogOut size={16} strokeWidth={1.6} />
              Sign out
            </button>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b border-border bg-bg/85 px-4 py-3 backdrop-blur md:hidden">
          <Brand />
          <button
            type="button"
            aria-label={menuOpen ? "Close menu" : "Open menu"}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
            className="rounded-lg border border-border p-2 text-muted"
          >
            {menuOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
        </header>

        {menuOpen && (
          <div className="border-b border-border bg-surface px-4 py-3 md:hidden">
            <NavLinks onNavigate={() => setMenuOpen(false)} />
            <div className="mt-3 flex items-center justify-between border-t border-border pt-3">
              <ThemeToggle />
              <button
                type="button"
                onClick={signOut}
                className="inline-flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm text-muted"
              >
                <LogOut size={16} /> Sign out
              </button>
            </div>
          </div>
        )}

        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
