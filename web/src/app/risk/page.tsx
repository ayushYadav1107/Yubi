import type { Metadata } from "next";

import { RiskView } from "./view";

export const metadata: Metadata = { title: "Risk & spreads" };

export default function Page() {
  return <RiskView />;
}
