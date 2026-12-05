import type { Metadata } from "next";

import { PricerView } from "./view";

export const metadata: Metadata = { title: "Pricer" };

export default function Page() {
  return <PricerView />;
}
