"use client";

import { BookOpen, CornerDownLeft, Menu, Moon, Search, Sun, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { useGet, usePost, type Resource } from "@/lib/api";
import { num, pct } from "@/lib/format";
import type { PriceResponse, QuoteIn, Ready } from "@/lib/types";
import { activeItem, GROUPS, NAV } from "./nav";
import { cn } from "./ui";

type Theme = "light" | "dark";

function useTheme() {
  const [theme, setTheme] = useState<Theme | null>(null);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read the attribute set by the pre-paint script
    setTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  }, []);
  const flip = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    setTheme(next);
  };
  return { theme, flip };
}

// ------------------------------------------------------------------- brand
function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("relative flex size-9 items-center justify-center rounded-xl bg-brand shadow-glow", className)}>
      <svg viewBox="0 0 32 32" className="size-5" aria-hidden>
        <path d="M5 22c3-1 5-3 7-7s4-6 11-7" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" />
        <path d="M5 26h20" stroke="#fff" strokeOpacity=".55" strokeWidth="1.6" strokeLinecap="round" />
        <circle cx="23" cy="8" r="2.4" fill="#fff" />
      </svg>
    </span>
  );
}

function Brand() {
  return (
    <Link href="/" className="flex items-center gap-3 px-2">
      <Logo />
      <span className="leading-tight">
        <span className="block text-[15px] font-semibold tracking-tight text-rail-ink">bondengine</span>
        <span className="block text-[11px] text-rail-ink-2">fixed-income analytics</span>
      </span>
    </Link>
  );
}

// --------------------------------------------------------------- navigation
function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const current = activeItem(usePathname());
  return (
    <nav aria-label="Main" className="flex flex-col gap-5">
      {GROUPS.map((g) => (
        <div key={g}>
          <div className="mb-1.5 px-3 text-[10px] font-semibold tracking-[0.14em] text-rail-ink-2/70 uppercase">{g}</div>
          <ul className="flex flex-col gap-0.5">
            {NAV.filter((n) => n.group === g).map(({ href, label, icon: Icon }) => {
              const active = current?.href === href;
              return (
                <li key={href}>
                  <Link
                    href={href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
                      active ? "bg-white/[0.07] font-medium text-white" : "text-rail-ink-2 hover:bg-white/[0.04] hover:text-rail-ink",
                    )}
                  >
                    {active && <span className="absolute inset-y-1.5 left-0 w-[3px] rounded-full bg-brand" aria-hidden />}
                    <Icon className={cn("size-4 transition-colors", active ? "text-[#a5b4fc]" : "group-hover:text-rail-ink")} aria-hidden />
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function StatusDot({ ok, loading }: { ok: boolean; loading: boolean }) {
  const color = ok ? "bg-good" : loading ? "bg-warning" : "bg-critical";
  return (
    <span className="relative flex size-2" aria-hidden>
      {ok && <span className={cn("ping-soft absolute inset-0 rounded-full", color)} />}
      <span className={cn("relative size-2 rounded-full", color)} />
    </span>
  );
}

function EngineCard({ ready }: { ready: Resource<Ready> & { reload: () => void } }) {
  const ok = !!ready.data && !ready.error;
  return (
    <button
      type="button"
      onClick={ready.reload}
      title="Click to re-check"
      className="w-full cursor-pointer rounded-xl border border-rail-line bg-white/[0.03] p-3 text-left transition-colors hover:bg-white/[0.06]"
    >
      <div className="flex items-center gap-2 text-xs font-medium text-rail-ink">
        <StatusDot ok={ok} loading={ready.loading} />
        {ok ? "Engine online" : ready.loading ? "Connecting…" : "Engine offline"}
        {ok && <span className="ml-auto rounded bg-white/[0.06] px-1.5 py-0.5 text-[10px] text-rail-ink-2">v{ready.data!.version}</span>}
      </div>
      {ok ? (
        <dl className="mt-2.5 grid grid-cols-3 gap-2 text-[10px] text-rail-ink-2">
          <div><dt>Bonds</dt><dd className="num mt-0.5 text-sm font-medium text-rail-ink">{ready.data!.bonds}</dd></div>
          <div><dt>Bids</dt><dd className="num mt-0.5 text-sm font-medium text-rail-ink">{ready.data!.bids}</dd></div>
          <div><dt>Round trip</dt><dd className="num mt-0.5 text-sm font-medium text-rail-ink">{ready.roundTripMs?.toFixed(0) ?? "–"}<span className="text-[10px] text-rail-ink-2"> ms</span></dd></div>
        </dl>
      ) : (
        <p className="mt-2 text-[11px] leading-snug text-rail-ink-2">{ready.error ?? "Waiting for the pricing API on port 8000."}</p>
      )}
    </button>
  );
}

function Rail({ ready, onSearch, onNavigate }: {
  ready: Resource<Ready> & { reload: () => void }; onSearch: () => void; onNavigate?: () => void;
}) {
  return (
    <div className="relative flex h-full flex-col gap-6 overflow-hidden bg-gradient-to-b from-rail to-rail-2 px-3 py-5">
      {/* faint brand glow at the top of the rail */}
      <div className="pointer-events-none absolute -top-24 -left-16 size-64 rounded-full bg-[#6366f1]/25 blur-3xl" aria-hidden />
      <div className="relative"><Brand /></div>
      <button
        type="button"
        onClick={onSearch}
        className="relative flex cursor-pointer items-center gap-2 rounded-lg border border-rail-line bg-white/[0.04] px-3 py-2 text-xs text-rail-ink-2 transition-colors hover:bg-white/[0.07] hover:text-rail-ink"
      >
        <Search className="size-3.5" aria-hidden />
        Search or jump to…
        <kbd className="ml-auto rounded border border-rail-line px-1.5 font-sans text-[10px]">Ctrl K</kbd>
      </button>
      <div className="relative min-h-0 flex-1 overflow-y-auto"><NavLinks onNavigate={onNavigate} /></div>
      <div className="relative flex flex-col gap-3">
        <EngineCard ready={ready} />
        <div className="flex items-center justify-between px-1 text-[11px] text-rail-ink-2">
          <a href="/docs" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 hover:text-rail-ink">
            <BookOpen className="size-3.5" aria-hidden /> API reference
          </a>
          <span>Illustrative data</span>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ ticker
/** The sample book, priced by the engine, scrolling across the header. */
function Ticker() {
  const samples = useGet<QuoteIn[]>("/api/v1/samples/quotes");
  const quotes = samples.data?.filter((q) => q.clean_price != null) ?? null;
  const priced = usePost<PriceResponse>("/api/v1/price", quotes ? { quotes } : null);
  const rows = priced.data?.rows.filter((r) => !r.error) ?? [];
  if (!rows.length) return <div className="flex-1" />;
  const items = (hidden: boolean) => (
    <ul className="flex shrink-0 items-center gap-8 pr-8" aria-hidden={hidden || undefined}>
      {rows.map((r) => (
        <li key={r.bond_id} className="flex items-center gap-2 text-xs whitespace-nowrap">
          <span className="font-medium text-ink">{r.bond_id}</span>
          <span className="num text-ink-2">{num(r.clean, 2)}</span>
          <span className="num rounded bg-accent-wash px-1.5 py-0.5 font-medium text-accent-ink">{pct(r.yield, 3)}</span>
          {r.workout_kind === "CALL" && <span className="text-[10px] text-ink-2">YTW {pct(r.yield_to_worst, 2)}</span>}
        </li>
      ))}
    </ul>
  );
  return (
    <div
      className="ticker relative hidden min-w-0 flex-1 overflow-hidden md:block"
      style={{ maskImage: "linear-gradient(90deg, transparent, #000 8%, #000 92%, transparent)" }}
      aria-label="Sample book: clean price and yield solved by the engine"
      role="region"
    >
      <div className="ticker-track flex w-max">{items(false)}{items(true)}</div>
    </div>
  );
}

// --------------------------------------------------------- command palette
function CommandPalette({ open, onClose, onToggleTheme }: { open: boolean; onClose: () => void; onToggleTheme: () => void }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  const items = useMemo(() => {
    const all = [
      ...NAV.map((n) => ({ id: n.href, label: n.label, hint: n.hint, icon: n.icon, run: () => router.push(n.href) })),
      { id: "docs", label: "API reference", hint: "Swagger / OpenAPI in a new tab", icon: BookOpen, run: () => window.open("/docs", "_blank") },
      { id: "theme", label: "Toggle theme", hint: "Switch light / dark", icon: Moon, run: onToggleTheme },
    ];
    const s = q.trim().toLowerCase();
    if (!s) return all;
    const inLabel = (i: (typeof all)[number]) => i.label.toLowerCase().includes(s);
    // matches in the name first, then matches in the description
    return [...all.filter(inLabel), ...all.filter((i) => !inLabel(i) && i.hint.toLowerCase().includes(s))];
  }, [q, router, onToggleTheme]);

  useEffect(() => {
    if (!open) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reset on open
    setQ("");
    setSel(0);
    requestAnimationFrame(() => input.current?.focus());
  }, [open]);

  if (!open) return null;
  const run = (i: number) => {
    const it = items[i];
    if (!it) return;
    onClose();
    it.run();
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, items.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
    else if (e.key === "Enter") { e.preventDefault(); run(sel); }
    else if (e.key === "Escape") { e.preventDefault(); onClose(); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center p-4 pt-[14vh]" role="dialog" aria-modal="true" aria-label="Command palette">
      <button type="button" aria-label="Close" className="absolute inset-0 cursor-default bg-black/40 backdrop-blur-sm" onClick={onClose} />
      <div className="relative w-full max-w-lg overflow-hidden rounded-2xl border border-line bg-surface shadow-2xl" style={{ animation: "rise .18s ease-out both" }}>
        <div className="flex items-center gap-3 border-b border-line px-4">
          <Search className="size-4 text-ink-2" aria-hidden />
          <input
            ref={input}
            value={q}
            onChange={(e) => { setQ(e.target.value); setSel(0); }}
            onKeyDown={onKey}
            placeholder="Jump to a page or action…"
            className="h-12 flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-ink-2"
            role="combobox"
            aria-expanded="true"
            aria-controls="palette-list"
            aria-activedescendant={items[sel] ? `palette-${sel}` : undefined}
          />
          <kbd className="rounded border border-line px-1.5 text-[10px] text-ink-2">Esc</kbd>
        </div>
        <ul id="palette-list" role="listbox" className="max-h-80 overflow-y-auto p-2">
          {items.length === 0 && <li className="px-3 py-6 text-center text-sm text-ink-2">No matches</li>}
          {items.map((it, i) => {
            const Icon = it.icon;
            return (
              <li
                key={it.id}
                id={`palette-${i}`}
                role="option"
                aria-selected={i === sel}
                onMouseMove={() => setSel(i)}
                onClick={() => run(i)}
                className={cn("flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2.5", i === sel && "bg-accent-wash")}
              >
                <span className={cn("flex size-8 items-center justify-center rounded-lg border border-line",
                  i === sel ? "border-transparent bg-brand text-white" : "bg-surface-2 text-ink-2")}>
                  <Icon className="size-4" aria-hidden />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-ink">{it.label}</span>
                  <span className="block truncate text-xs text-ink-2">{it.hint}</span>
                </span>
                {i === sel && <CornerDownLeft className="size-3.5 text-ink-2" aria-hidden />}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}

// -------------------------------------------------------------- page header
/** Title block for every page; the eyebrow comes from the navigation config. */
export function PageHeader({ title, description, children }: {
  title: string; description: ReactNode; children?: ReactNode;
}) {
  const item = activeItem(usePathname());
  const Icon = item?.icon;
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-3xl">
        {item && Icon && (
          <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-line bg-surface/70 py-1 pr-3 pl-1 text-xs font-medium text-ink-2 shadow-xs backdrop-blur">
            <span className="flex size-5 items-center justify-center rounded-full bg-brand text-white"><Icon className="size-3" aria-hidden /></span>
            {item.group}
          </div>
        )}
        <h1 className="text-3xl font-semibold tracking-tight text-ink">{title}</h1>
        <p className="mt-2 text-sm leading-relaxed text-ink-2">{description}</p>
      </div>
      {children}
    </div>
  );
}

// -------------------------------------------------------------------- shell
export function Shell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [palette, setPalette] = useState(false);
  const { theme, flip } = useTheme();
  const ready = useGet<Ready>("/api/ready");
  const ok = !!ready.data && !ready.error;
  const current = activeItem(usePathname());

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((p) => !p);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 lg:block">
        <Rail ready={ready} onSearch={() => setPalette(true)} />
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button type="button" aria-label="Close navigation" className="absolute inset-0 bg-black/50" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72">
            <Rail ready={ready} onSearch={() => { setOpen(false); setPalette(true); }} onNavigate={() => setOpen(false)} />
            <button type="button" aria-label="Close navigation" onClick={() => setOpen(false)}
                    className="absolute top-5 right-3 p-2 text-rail-ink-2 hover:text-rail-ink"><X className="size-4" /></button>
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-4 border-b border-line bg-page/70 px-4 backdrop-blur-xl sm:px-8">
          <button type="button" aria-label="Open navigation" onClick={() => setOpen(true)} className="-ml-2 p-2 text-ink-2 lg:hidden">
            <Menu className="size-5" />
          </button>
          {current && (
            <div className="flex shrink-0 items-center gap-1.5 text-sm">
              <span className="text-ink-2">{current.group}</span>
              <span className="text-ink-2/50">/</span>
              <span className="font-medium text-ink">{current.label}</span>
            </div>
          )}
          <Ticker />
          <div className="ml-auto flex shrink-0 items-center gap-1.5">
            <span className="flex items-center gap-2 rounded-full border border-line bg-surface/70 px-2.5 py-1 text-xs text-ink-2 lg:hidden">
              <StatusDot ok={ok} loading={ready.loading} />{ok ? "API" : "Offline"}
            </span>
            <button type="button" onClick={() => setPalette(true)} aria-label="Open command palette"
                    className="inline-flex size-8 cursor-pointer items-center justify-center rounded-lg text-ink-2 hover:bg-surface-2 hover:text-ink">
              <Search className="size-4" />
            </button>
            <button type="button" onClick={flip} aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
                    className="inline-flex size-8 cursor-pointer items-center justify-center rounded-lg text-ink-2 hover:bg-surface-2 hover:text-ink">
              {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </button>
          </div>
        </header>
        <main className="rise mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-8">{children}</main>
      </div>

      <CommandPalette open={palette} onClose={() => setPalette(false)} onToggleTheme={flip} />
    </div>
  );
}
