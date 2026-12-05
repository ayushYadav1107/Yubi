import type { Metadata } from "next";

import { PerformanceView } from "./view";

export const metadata: Metadata = { title: "Performance" };

export default function Page() {
  return <PerformanceView />;
}
