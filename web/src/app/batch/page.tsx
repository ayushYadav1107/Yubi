import type { Metadata } from "next";

import { BatchView } from "./view";

export const metadata: Metadata = { title: "Batch pricing" };

export default function Page() {
  return <BatchView />;
}
