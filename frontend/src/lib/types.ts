export type Option = {
  name: string;
  type: "select" | "int" | "text" | "password" | "pages" | "bool" | "order";
  label: string;
  default?: string | number | boolean;
  choices?: { value: string; label: string }[];
  min?: number;
  max?: number;
  required?: boolean;
  help?: string;
  hidden?: boolean;
  /** Only shown (and only used by the server) when another option has this value ("!v": any value but v). */
  show_if?: { option: string; value: string };
};
export type ToolInfo = {
  slug: string;
  category: string;
  path: string;
  name: string;
  short: string;
  mode: "client" | "api" | "job";
  /** Job tools: uploaded files (default) or a web address the server fetches. */
  input?: "files" | "url";
  /** Job tools that can be a workflow step: run per file ("each") or once with all files, and the types they make. */
  workflow?: { each: boolean; makes: string[]; takes: string[]; extensions: string[] };
  accepts: string[];
  extensions: string[];
  min_files: number;
  max_files: number;
  options: Option[];
  steps: string[];
  faqs: { q: string; a: string }[];
  related: string[];
  /** main address, when the same tool exists at two */
  canonical?: string;
  title?: string; // search title without the site name
  description?: string;
  keywords: string[];
  popular?: boolean;
  added_at?: string;
  sort_order?: number;
  visible?: boolean;
};
export type Category = { slug: string; name: string; description: string; visible?: boolean;
  /** Search title and description, a few paragraphs on choosing a tool, and tools grouped by task (backend/app/tools/seo_text.py) */
  title?: string; seo_description?: string; about?: string[]; faqs?: { q: string; a: string }[]; groups?: { name: string; tools: string[] }[] };
export type Catalogue = { categories: Category[]; tools: ToolInfo[]; presets?: PresetInfo[] };
/** A page for a specific need: a tool opened with preset settings and its own text (backend/app/tools/presets.py). */
export type PresetInfo = { slug: string; tool: string; category: string; path: string; name: string; title: string; description: string; intro: string;
  defaults: Record<string, unknown>; steps: string[]; advice: string[]; faqs: { q: string; a: string }[];
  sources: { text: string; title: string; url: string }[]; checked: string; keywords: string[] };
export type JobOut = { id: string; name: string; size: number; mime: string };
export type Job = {
  id: string;
  tool: string;
  tool_name: string;
  state: string;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  expires_at: string;
  outputs: JobOut[];
  /** Shown with a completed result, e.g. whether a target size was reached. */
  note?: string | null;
  input_bytes?: number;
  /** Workflows, while processing: "Step 2 of 4: Watermark". */
  progress?: string | null;
};
export type WorkflowStep = { tool: string; options: Record<string, unknown> };
export type WorkflowLimits = { enabled: boolean; max_steps: number; batch_files: number; saved: number; conditions?: boolean };
export type WorkflowCheck = { type: "words"; words: string; match: "any" | "all" } | { type: "size"; mb: number } | { type: "pages"; pages: number };
export type WorkflowArm = { steps: WorkflowStep[]; email: boolean; keep: boolean };
export type WorkflowBranch = { check: WorkflowCheck; yes: WorkflowArm; no: WorkflowArm };
export type SavedWorkflow = { id: string; name: string; steps: WorkflowStep[]; branch?: WorkflowBranch | null; created_at: string; updated_at: string; last_run_at: string | null };
export type Me = {
  id: string;
  email: string;
  display_name: string | null;
  status: string;
  verified: boolean;
  is_super_admin: boolean;
  permissions: string[];
  created_at: string;
  mfa_enabled: boolean;
  is_admin: boolean;
} | null;
export type SiteConfig = {
  branding: { site_name: string; tagline: string; theme?: string };
  limits: { max_upload_mb: number; retention_minutes: number; anon_daily_jobs: number; user_daily_jobs: number; pro_retention_minutes?: number | null };
  analytics: { umami: { enabled: boolean; script_url: string; website_id: string }; ga4: { enabled: boolean; measurement_id: string }; custom?: { url: string } };
  privacy: { policy_version: string; honor_gpc: boolean; grievance_email: string; grievance_officer_name: string; legal_name?: string; postal_address?: string };
  registration: { enabled: boolean; magic_links_enabled: boolean };
  plans?: { pricing_page_enabled: boolean };
  announcements: { id: number; message: string; level: string }[];
  faqs: { q: string; a: string }[];
  seo?: Record<string, { title: string; description: string; noindex: boolean }>;
};

export type PlanLimits = { daily_jobs: number; max_upload_mb: number; max_files_per_job: number; retention_minutes: number; ocr_max_pages: number; priority: boolean; api_daily_jobs: number };
export type PlanInfo = { slug: string; name: string; description: string; price_month_paise: number | null; price_year_paise: number | null; limits: PlanLimits; features: string[]; active: boolean; sort_order: number };
export type PublicPlans = { free: PlanLimits & { anon_daily_jobs: number }; plans: PlanInfo[]; instructions: string; online_payment: boolean; tax?: import("@/lib/gst").PublicTax };
export type Entitlements = PlanLimits & { plan: string; plan_name: string; plan_ends_at: string | null };
export type PlanGrantT = { id: string; plan: string; plan_name: string; starts_at: string; ends_at: string; period: string; source: string; state: "active" | "scheduled" | "expired" | "revoked"; amount_paise: number | null; reference: string | null; created_at: string; revoked_at: string | null; revoke_reason: string | null; email?: string; invoice?: InvoiceT | null };
export type InvoiceT = { id: string; number: string; kind: "tax_invoice" | "receipt"; issued_at: string; total_paise: number; cancelled: boolean; cancel_reason: string | null; grant_id: string | null; email?: string; buyer_name?: string };
export type PlanRequestT = { id: string; plan: string; plan_name: string; period: "month" | "year"; message: string | null; bill?: import("@/components/BillingFields").Bill; status: "open" | "granted" | "declined" | "cancelled"; created_at: string; resolved_at: string | null; email?: string };
export type MyPlan = { entitlements: Entitlements; remaining_today: number; grants: PlanGrantT[]; requests: PlanRequestT[]; invoices?: InvoiceT[]; pricing_page_enabled: boolean };
