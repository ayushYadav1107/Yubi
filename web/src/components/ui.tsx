// shadcn/ui-style primitives (cva + tailwind-merge), themed by the tokens in globals.css.
import { cva, type VariantProps } from "class-variance-authority";
import { clsx, type ClassValue } from "clsx";
import { AlertTriangle, Loader2 } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

// ------------------------------------------------------------------ surfaces
export function Card({ className, ...p }: ComponentProps<"section">) {
  return <section className={cn("rounded-xl border border-line bg-surface shadow-xs", className)} {...p} />;
}

export function CardHeader({ title, subtitle, action, className }: {
  title: ReactNode; subtitle?: ReactNode; action?: ReactNode; className?: string;
}) {
  return (
    <header className={cn("flex items-start justify-between gap-4 px-5 pt-4 pb-3", className)}>
      <div className="min-w-0">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        {subtitle && <p className="mt-0.5 text-xs text-ink-2">{subtitle}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </header>
  );
}

export function CardBody({ className, ...p }: ComponentProps<"div">) {
  return <div className={cn("px-5 pb-5", className)} {...p} />;
}

export function PageHeader({ title, description, children }: {
  title: string; description: ReactNode; children?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-3xl">
        <h1 className="text-2xl font-semibold tracking-tight text-ink">{title}</h1>
        <p className="mt-1 text-sm text-ink-2">{description}</p>
      </div>
      {children}
    </div>
  );
}

// ------------------------------------------------------------------- buttons
const button = cva(
  "inline-flex items-center justify-center gap-2 rounded-lg text-sm font-medium transition-colors " +
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent " +
    "disabled:pointer-events-none disabled:opacity-50 cursor-pointer",
  {
    variants: {
      variant: {
        primary: "bg-accent text-white hover:opacity-90",
        secondary: "border border-line bg-surface text-ink hover:bg-surface-2",
        ghost: "text-ink-2 hover:bg-surface-2 hover:text-ink",
      },
      size: { sm: "h-8 px-3", md: "h-9 px-4", icon: "h-9 w-9" },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export function Button({ className, variant, size, loading, children, ...p }:
  ComponentProps<"button"> & VariantProps<typeof button> & { loading?: boolean }) {
  return (
    <button className={cn(button({ variant, size }), className)} disabled={loading || p.disabled} {...p}>
      {loading && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

// -------------------------------------------------------------------- fields
const control =
  "h-9 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink num " +
  "placeholder:text-ink-2/70 focus:outline-2 focus:outline-offset-0 focus:outline-accent " +
  "aria-invalid:border-critical";

export function Field({ label, hint, children, className }: {
  label: string; hint?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <label className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <span className="text-xs font-medium text-ink-2">{label}</span>
      {children}
      {hint && <span className="text-[11px] text-ink-2">{hint}</span>}
    </label>
  );
}

export function Input({ className, ...p }: ComponentProps<"input">) {
  return <input className={cn(control, className)} {...p} />;
}

export function Select({ className, ...p }: ComponentProps<"select">) {
  return <select className={cn(control, "pr-8", className)} {...p} />;
}

export function Textarea({ className, ...p }: ComponentProps<"textarea">) {
  return <textarea className={cn(control, "h-auto py-2 font-mono text-xs leading-5", className)} {...p} />;
}

/** Segmented control: a small set of mutually exclusive options. */
export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-lg border border-line bg-surface-2 p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "h-8 cursor-pointer rounded-md px-3 text-xs font-medium transition-colors",
            value === o.value ? "bg-surface text-ink shadow-xs" : "text-ink-2 hover:text-ink",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------- display
const badge = cva("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium", {
  variants: {
    tone: {
      neutral: "bg-surface-2 text-ink-2",
      accent: "bg-accent-wash text-accent-ink",
      good: "bg-good/12 text-good-ink",
      critical: "bg-critical/12 text-critical",
      warning: "bg-warning/18 text-ink",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({ className, tone, ...p }: ComponentProps<"span"> & VariantProps<typeof badge>) {
  return <span className={cn(badge({ tone }), className)} {...p} />;
}

/** Stat tile: label, value, optional caption. Proportional figures for the value. */
export function Stat({ label, value, caption, className }: {
  label: string; value: ReactNode; caption?: ReactNode; className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <div className="text-xs text-ink-2">{label}</div>
      <div className="mt-1 truncate text-xl font-semibold tracking-tight text-ink">{value}</div>
      {caption && <div className="mt-0.5 truncate text-xs text-ink-2">{caption}</div>}
    </div>
  );
}

export function StatGrid({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-3 lg:grid-cols-4", className)}>{children}</div>;
}

export function ErrorNote({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div role="alert" className={cn(
      "flex items-start gap-2 rounded-lg border border-critical/30 bg-critical/8 px-3 py-2 text-sm text-ink", className)}>
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-critical" aria-hidden />
      <span className="min-w-0 break-words">{children}</span>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-surface-2", className)} aria-hidden />;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="flex h-40 items-center justify-center text-sm text-ink-2">{children}</div>;
}

// --------------------------------------------------------------------- table
export function Table({ className, ...p }: ComponentProps<"table">) {
  return (
    <div className="overflow-x-auto">
      <table className={cn("w-full border-collapse text-sm", className)} {...p} />
    </div>
  );
}

export function Th({ className, align = "left", ...p }: ComponentProps<"th"> & { align?: "left" | "right" }) {
  return (
    <th
      scope="col"
      className={cn(
        "border-b border-line px-3 py-2 text-xs font-medium whitespace-nowrap text-ink-2 first:pl-5 last:pr-5",
        align === "right" ? "text-right" : "text-left", className)}
      {...p}
    />
  );
}

export function Td({ className, align = "left", ...p }: ComponentProps<"td"> & { align?: "left" | "right" }) {
  return (
    <td
      className={cn(
        "border-b border-line px-3 py-2 whitespace-nowrap text-ink first:pl-5 last:pr-5",
        align === "right" ? "num text-right" : "text-left", className)}
      {...p}
    />
  );
}
