import type { Metadata } from "next";

import { PrimaryView } from "./view";

export const metadata: Metadata = { title: "Primary market" };

export default function Page() {
  return <PrimaryView />;
}
