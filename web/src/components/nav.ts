import {
  Activity, Calculator, ChartSpline, Gauge, Gavel, LayoutDashboard, Library, Rows3, type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  group: "Analytics" | "Markets" | "System";
  icon: LucideIcon;
  /** One line for the command palette. */
  hint: string;
}

/** Single source for the sidebar, page headers and the command palette. */
export const NAV: NavItem[] = [
  { href: "/", label: "Overview", group: "Analytics", icon: LayoutDashboard, hint: "Curve, sample book, spreads" },
  { href: "/pricer", label: "Pricer", group: "Analytics", icon: Calculator, hint: "Price or yield one bond, live" },
  { href: "/batch", label: "Batch pricing", group: "Analytics", icon: Rows3, hint: "Price a CSV book in one request" },
  { href: "/risk", label: "Risk & spreads", group: "Analytics", icon: Activity, hint: "Z/G-spread, key rates, scenarios" },
  { href: "/curve", label: "Yield curve", group: "Markets", icon: ChartSpline, hint: "Bootstrap and edit the par curve" },
  { href: "/bonds", label: "Term sheets", group: "Markets", icon: Library, hint: "Registry, schedules, conventions" },
  { href: "/primary", label: "Primary market", group: "Markets", icon: Gavel, hint: "Book building and demand elasticity" },
  { href: "/performance", label: "Performance", group: "System", icon: Gauge, hint: "Throughput benchmark and latency" },
];

export const GROUPS = ["Analytics", "Markets", "System"] as const;

export function activeItem(path: string): NavItem | undefined {
  return NAV.find((n) => (n.href === "/" ? path === "/" : path.startsWith(n.href)));
}
