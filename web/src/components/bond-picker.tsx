"use client";

import { Field, Select } from "@/components/ui";
import type { TermSheet } from "@/lib/types";

export function BondPicker({ bonds, value, onChange, label = "Bond" }: {
  bonds: TermSheet[] | null; value: string; onChange: (id: string) => void; label?: string;
}) {
  return (
    <Field label={label}>
      <Select value={value} onChange={(e) => onChange(e.target.value)} disabled={!bonds}>
        {!bonds && <option>Loading…</option>}
        {bonds?.map((b) => (
          <option key={b.bond_id} value={b.bond_id}>
            {b.bond_id}{b.meta.issuer ? ` — ${b.meta.issuer}` : ""}
          </option>
        ))}
      </Select>
    </Field>
  );
}
