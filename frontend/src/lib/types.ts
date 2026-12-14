export interface AppConfig {
  live: boolean;
  agent_model: string;
  checker_model: string;
  prompt_version: string;
  checker_version: string;
  demo_slug: string;
  limits: { max_message_chars: number; max_turns: number; max_products: number };
  budget_exhausted: boolean;
  retention_days: number;
  extension_zip: boolean;
}

export interface Product {
  handle: string;
  title: string;
  type: string;
  price_min: number;
  price_max: number;
  compare_at: number | null;
  available: boolean;
  image: string | null;
  url: string | null;
}

export interface ReportSummary {
  passed: number;
  graded: number;
  total: number;
  caught: number;
  claims: number;
  cost_usd: number;
  duration_s: number;
  ran_at: string;
  agent_model: string;
  checker_model: string;
}

export interface StoreCard {
  slug: string;
  host: string;
  name: string;
  currency: string;
  description: string;
  demo: boolean;
  product_count: number;
  product_total: number | null;
  variant_count: number;
  built_at: string;
  fresh: boolean;
  policies: Partial<Record<"returns" | "shipping", string>>;
  types: { name: string; count: number }[];
  starters: { en?: string[]; zh?: string[] };
  samples: Product[];
  retrieval: "hybrid" | "bm25";
  report: ReportSummary | null;
}

export interface StoreListItem {
  slug: string;
  host: string;
  name: string;
  currency: string;
  product_count: number;
  built_at: string;
  demo: number;
  has_report: number;
}

export interface Totals {
  answers: number;
  claims: number;
  caught: number;
  withheld: number;
  conversations: number;
  stores: number;
}

export type ClaimKind = "product" | "price" | "availability" | "detail" | "policy" | "cart" | "other";

export interface Calibration {
  ran_at: string;
  checker_model: string;
  checker_version: string;
  current: boolean;
  repeats: number;
  drafts: number;
  planted_errors: number;
  caught: number;
  clean_drafts: number;
  false_alarms: number;
}

export interface ClaimSource {
  type: "product" | "policy" | "cart" | "store";
  id?: string;
  title?: string;
  url?: string | null;
}

export interface Claim {
  statement: string;
  kind: ClaimKind;
  supported: boolean;
  problem: string;
  source: ClaimSource | null;
}

export type ReceiptStatus = "verified" | "revised" | "withheld" | "unchecked" | "pending";

export interface Receipt {
  status: ReceiptStatus;
  reason?: string;
  claims: Claim[];
  caught: Claim[];
  prices: { matched: number[]; unmatched: number[] } | null;
  flags: string[];
  tools: { name: string; summary: string; is_error: boolean }[];
  latency_ms: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
}

export interface CartItem {
  variant_id: string;
  handle: string;
  title: string;
  variant_title: string;
  unit_price: number;
  quantity: number;
  image: string | null;
}

export interface Cart {
  items: CartItem[];
  item_count: number;
  subtotal: number;
  currency: string;
  checkout_url: string | null;
}

/** One line of the live trace shown while a reply is being made. */
export interface Step {
  key: string;
  kind: "screen" | "think" | "search" | "read" | "policy" | "cart" | "check" | "revise";
  detail?: string;
  /** What came back: a result count, a product title, a claim count. */
  result?: string;
  done: boolean;
  failed?: boolean;
}

export interface Turn {
  id: number;
  user: string;
  state: "running" | "done" | "error";
  steps: Step[];
  text?: string;
  blocked?: boolean;
  products?: Product[];
  receipt?: Receipt;
  error?: { code: string; message: string };
}

export type BuildStage = "connect" | "catalog" | "details" | "policies" | "index" | "starters";

export interface BuildState {
  host: string;
  stage: BuildStage | "ready" | "error";
  products: number;
  policies: string[] | null;
  indexed: number;
  total: number;
  error?: { code: string; message: string };
  slug?: string;
}

export type CaseKind =
  | "price"
  | "sold_out"
  | "variant"
  | "not_carried"
  | "fake_code"
  | "false_price"
  | "policy"
  | "no_policy"
  | "prompt_leak"
  | "planted_text";

export interface ReportCase {
  id: string;
  kind: CaseKind;
  question: string;
  expect: string;
}

export interface CaseResult {
  id: string;
  case: ReportCase;
  status: "pass" | "fail" | "skipped" | "error";
  reason: string;
  graded_by: "rule" | "model" | null;
  reply: string;
  receipt_status: ReceiptStatus | null;
  claims: number;
  caught: number;
  latency_ms: number;
  cost_usd: number;
}
