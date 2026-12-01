"use client";

import { Loader2 } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { useRequireAuth } from "@/components/auth-provider";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { session, loading } = useRequireAuth();

  if (loading || !session) {
    return (
      <div className="flex min-h-dvh items-center justify-center">
        <div className="flex items-center gap-2 text-sm text-muted">
          <Loader2 size={18} className="animate-spin" />
          Loading your workspace…
        </div>
      </div>
    );
  }

  return <AppShell>{children}</AppShell>;
}
