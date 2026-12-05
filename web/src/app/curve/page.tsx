import type { Metadata } from "next";

import { CurveView } from "./view";

export const metadata: Metadata = { title: "Yield curve" };

export default function Page() {
  return <CurveView />;
}
