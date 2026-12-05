import type { Metadata } from "next";

import { BondsView } from "./view";

export const metadata: Metadata = { title: "Term sheets" };

export default function Page() {
  return <BondsView />;
}
