"use client";

import {
  Activity, BookOpen, Calculator, ChartSpline, Gauge, Gavel, LayoutDashboard, Library, Menu, Moon, Rows3, Sun, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { useGet } from "@/lib/api";
import type { Ready } from "@/lib/types";
import { cn } from "./ui";

const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/pricer", label: "Pricer", icon: Calculator },
  { href: "/batch", label: "Batch pricing", icon: Rows3 },
  { href: "/risk", label: "Risk & spreads", icon: Activity },
  { href: "/curve", label: "Yield curve", icon: ChartSpline },
  { href: "/bonds", label: "Term sheets", icon: Library },
  { href: "/primary", label: "Primary market", icon: Gavel },
  { href: "/performance", label: "Performance", icon: Gauge },
] as const;

function ThemeToggle() {
  const [theme, setTheme] = useState<"light" | "dark" | null>(null);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read the attribute set by the pre-paint script
    setTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  }, []);
  const flip = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    setTheme(next);
  };
  return (
    <button
      type="button"
      onClick={flip}
      aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
      className="inline-flex size-8 cursor-pointer items-center justify-center rounded-lg text-ink-2 hover:bg-surface-2 hover:text-ink"
    >
      {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </button>
  );
}

function ApiStatus() {
  const ready = useGet<Ready>("/api/ready");
  const ok = !!ready.data && !ready.error;
  const label = ready.loading && !ready.data ? "Connecting…" : ok ? `API v${ready.data!.version}` : "API offline";
  return (
    <button
      type="button"
      onClick={ready.reload}
      title={ok ? `${ready.data!.bonds} bonds · ${ready.data!.curve} · click to re-check` : ready.error ?? "click to retry"}
      className="inline-flex cursor-pointer items-center gap-2 rounded-full border border-line px-2.5 py-1 text-xs text-ink-2 hover:text-ink"
    >
      <span className={cn("size-2 rounded-full", ok ? "bg-good" : ready.loading ? "bg-warning" : "bg-critical")} aria-hidden />
      {label}
      {ok && ready.roundTripMs !== null && <span className="num text-ink-2">{ready.roundTripMs.toFixed(0)} ms</span>}
    </button>
  );
}

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const path = usePathname();
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? path === "/" : path.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors",
              active ? "bg-accent-wash font-medium text-accent-ink" : "text-ink-2 hover:bg-surface-2 hover:text-ink",
            )}
          >
            <Icon className="size-4" aria-hidden />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

function Brand() {
  return (
    <Link href="/" className="flex items-center gap-2.5 px-3">
      <span className="flex size-8 items-center justify-center rounded-lg bg-accent text-white">
        <ChartSpline className="size-4" aria-hidden />
      </span>
      <span className="leading-tight">
        <span className="block text-sm font-semibold text-ink">bondengine</span>
        <span className="block text-[11px] text-ink-2">fixed-income analytics</span>
      </span>
    </Link>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col gap-6 border-r border-line bg-surface py-5 lg:flex">
        <Brand />
        <div className="px-3"><NavLinks /></div>
        <div className="mt-auto px-6 text-[11px] leading-relaxed text-ink-2">
          <a href="/docs" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-ink">
            <BookOpen className="size-3.5" aria-hidden /> API reference
          </a>
          <p className="mt-2">Sample data is illustrative, not market data.</p>
        </div>
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button type="button" aria-label="Close navigation" className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 flex w-64 flex-col gap-6 bg-surface py-5">
            <div className="flex items-center justify-between pr-3">
              <Brand />
              <button type="button" aria-label="Close navigation" onClick={() => setOpen(false)} className="p-2 text-ink-2"><X className="size-4" /></button>
            </div>
            <div className="px-3"><NavLinks onNavigate={() => setOpen(false)} /></div>
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-line bg-page/85 px-4 backdrop-blur sm:px-8">
          <button type="button" aria-label="Open navigation" onClick={() => setOpen(true)} className="p-2 text-ink-2 lg:hidden">
            <Menu className="size-5" />
          </button>
          <div className="ml-auto flex items-center gap-2">
            <ApiStatus />
            <ThemeToggle />
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-8">{children}</main>
      </div>
    </div>
  );
}
