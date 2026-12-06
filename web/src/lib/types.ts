// Mirrors the response models in src/bondengine/api.py (OpenAPI at /docs).
// Yields are decimals (0.0718 = 7.18%); prices are per 100 face.

export type Num = number | null;

export interface TermSheet {
  bond_id: string;
  issue_date: string;
  maturity_date: string;
  coupon_rate: number;
  frequency: number;
  day_count: string;
  face_value: number;
  redemption_price: number;
  calendar: string;
  payment_roll: string;
  maturity_roll: string;
  redemption_accrual_adjusted: boolean;
  end_of_month: boolean;
  stub: string;
  first_coupon_date: string | null;
  penultimate_coupon_date: string | null;
  amortization: { date: string; amount: number }[];
  calls: { date: string; price: number }[];
  yield_convention: string;
  quote_basis: string;
  compounding: number | null;
  settlement_days: number;
  record_days: number;
  market: string;
  meta: { issuer?: string; rating?: string; sector?: string; [k: string]: unknown };
}

export interface QuoteIn {
  bond_id: string;
  settlement?: string | null;
  clean_price?: number | null;
  yield?: number | null;
}

export interface PriceRow {
  bond_id: string;
  settlement: string | null;
  input: "price" | "yield" | null;
  dirty: Num;
  clean: Num;
  accrued: Num;
  yield: Num;
  macaulay: Num;
  modified: Num;
  convexity: Num;
  dv01: Num;
  yield_to_worst: Num;
  workout_date: string | null;
  workout_kind: string | null;
  error: string | null;
}

export interface AnalyticsRow extends PriceRow {
  z_spread_bp: Num;
  g_spread_bp: Num;
  effective_duration: Num;
  effective_convexity: Num;
  pv01: Num;
  key_rate_durations: Record<string, Num> | null;
  scenario_pnl: Record<string, Num> | null;
}

export interface BatchSummary {
  rows: number;
  ok: number;
  failed: number;
  elapsed_ms: number;
}

export interface PriceResponse {
  summary: BatchSummary;
  rows: PriceRow[];
}

export interface AnalyticsResponse {
  summary: BatchSummary;
  curve: string;
  key_rates: number[];
  rows: AnalyticsRow[];
}

export interface Period {
  index: number;
  accrual_start: string;
  accrual_end: string;
  payment_date: string;
  regular: boolean;
  outstanding: number;
  coupon: number;
  principal: number;
  cash_flow: number;
  receivable: boolean | null;
}

export interface ScheduleResponse {
  bond: TermSheet;
  settlement: string | null;
  accrued: Num;
  ex_coupon: boolean | null;
  periods: Period[];
}

export interface ProfileResponse {
  bond_id: string;
  settlement: string;
  points: { yield: number; clean: Num; modified: Num; convexity: Num }[];
}

export interface CurveSample {
  tenor: number;
  zero: number;
  par: number;
  forward_3m: number;
  df: number;
}

export interface CurveResponse {
  name: string;
  as_of: string | null;
  interpolation: string;
  points: { tenor: number; zero: number }[];
  sampled: CurveSample[];
  /** The quoted points the curve was built from. */
  source: CurveIn | null;
}

export interface CurveIn {
  name?: string;
  as_of?: string | null;
  type: "par" | "zero";
  frequency?: 1 | 2 | 4 | 12;
  interpolation?: string;
  points: { tenor: string | number; rate: number }[];
}

export interface Bid {
  bidder: string;
  yield: number;
  amount: number;
  time: number;
}

export interface BookBuildResponse {
  rule: "YIELD_TIME" | "PRO_RATA";
  cutoff_yield: Num;
  issue_size: number;
  green_shoe: number;
  total_allotted: number;
  total_bids: number;
  eligible_demand: number;
  subscription: number;
  fully_subscribed: boolean;
  weighted_avg_yield: Num;
  notes: string[];
  allotments: (Bid & { allotted: number })[];
  demand_curve: { yield: number; cumulative: number }[];
}

export interface ElasticityResponse {
  bond_id: string;
  settlement: string;
  fit: {
    elasticity: Num;
    se: Num;
    ci95: number[];
    t_stat: Num;
    r2: Num;
    n: number;
    intercept: Num;
    resid_std: Num;
  };
  demand_yield_semi_elasticity: Num;
  points: { price: number; quantity: number }[];
  clearing: { size: number; price: number; yield: number; yield_ci95: number[]; price_ci95: number[] }[];
  caveat: string;
}

export interface Meta {
  version: string;
  max_rows: number;
  markets: Record<string, Record<string, unknown>>;
  day_counts: string[];
  rolls: string[];
  stubs: string[];
  yield_conventions: string[];
  quote_bases: string[];
  interpolations: string[];
  allotment_rules: string[];
  default_key_rates: number[];
  scenarios: string[];
}

export interface Ready {
  status: "ready";
  version: string;
  bonds: number;
  curve: string;
  bids: number;
  sample_quotes: number;
  loaded_at: string;
}

export interface BenchResult {
  environment: { python: string; numpy: string; machine: string; processor: string };
  instruments: number;
  cash_flows: number;
  failed_rows: number;
  seconds: {
    build_cold: number;
    build_warm: number;
    price_from_yield: number;
    yield_from_price: number;
    yield_to_worst_incl_build: number;
  };
  throughput_per_sec: { price_from_yield: number; yield_from_price: number; end_to_end_cold: number };
  solver_iterations: number;
  round_trip_max_abs_yield_error: number;
  single_request_latency_us: { p50: number; p99: number };
}
