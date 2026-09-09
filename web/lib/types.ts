// Hand-written from docs/architecture/api_contract.md.
// Regenerate from OpenAPI later if/when the contract churns.

export type Domain = "fitness" | "diet" | "learning" | "sleep" | "career" | "mental";
export type Difficulty = "easy" | "medium" | "hard";
export type Tier = "hard" | "soft" | "preferences";
// Matches api/schemas.py BlockKind exactly — was badly out of sync
// ("study"/"work"/"meditation"/"career"/"other", none of which the backend
// ever sends) until the production-readiness pass caught it.
export type BlockKind =
  | "deep_work" | "shallow" | "exercise" | "meal" | "meal_prep"
  | "grocery" | "sleep" | "wind_down" | "nap" | "meeting" | "admin"
  | "networking" | "review" | "rest" | "mental_offload"
  | "mindfulness" | "social" | "reflection";
export type BlockStatus = "pending" | "done" | "skipped" | "partial";
export type Outcome = "done" | "skipped" | "partial";
export type Strategy = "push" | "consistent" | "reduce";
export type NotificationFrequency = "low" | "medium" | "high";

export interface ApiError {
  type: string;
  title: string;
  status: number;
  detail?: string;
  instance?: string;
  errors?: unknown;
}

export interface Goal {
  goal_id: string;
  domain: Domain;
  text: string;
  active: boolean;
  created_at: string;
}

export interface Constraint {
  constraint_id: string;
  kind: string;
  value: unknown;
  hard: boolean;
  source: string;
  created_at: string;
}

export interface CalendarEvent {
  event_id: string;
  label: string;
  rrule?: string | null;
  starts_at: string;
  ends_at: string;
}

export interface UserMetric {
  metric_id: string;
  effective_date: string;
  bodyweight_kg?: number | null;
  calorie_target?: number | null;
  source: string;
  created_at: string;
}

export interface MeProfile {
  user_id: string;
  email?: string | null;
  name?: string | null;
  domains: Domain[];
  wake_time?: string | null;
  sleep_window?: { start: string; end: string } | null;
  difficulty: Partial<Record<Domain, Difficulty>>;
  current_metrics?: { effective_date: string; bodyweight_kg?: number; calorie_target?: number } | null;
  notification_frequency: NotificationFrequency;
  paused_until?: string | null;
  strategy_hint?: Strategy | null;
}

export interface RuleEntry {
  id: string;
  text: string;
  rationale: string;
  enforcement: { kind: string; spec: unknown };
  tier: Tier;
  disabled: boolean;
  user_toggleable: boolean;
  disabled_reason?: string | null;
}

export interface RulesByDomain {
  domain: Domain | "all";
  hard: RuleEntry[];
  soft: RuleEntry[];
  preferences: RuleEntry[];
}

export interface PlanBlock {
  block_id: string;
  task_id?: string | null;
  kind: BlockKind;
  start: string;
  end: string;
  goal_id?: string | null;
  status: BlockStatus;
  reason?: string | null;
  title?: string | null;
  intensity?: "low" | "medium" | "high" | null;
  tags?: string[] | null;
}

export interface PlanDecision {
  kind: "moved" | "added" | "dropped" | "shortened" | "lengthened" | "kept";
  block_id?: string | null;
  from?: string | null;
  to?: string | null;
  reason: string;
}

export interface DynamicState {
  state_date: string;
  multipliers: Partial<Record<Domain, number>>;
  posture: Partial<Record<Domain, "pressure" | "compassion" | "neutral">>;
  rationale: Partial<Record<Domain, string>>;
}

export interface PlanToday {
  plan_id: string;
  horizon: "day" | "week";
  date: string;
  blocks: PlanBlock[];
  decisions: PlanDecision[];
  tip_of_the_day?: { tip_id: string; text: string; domain: Domain } | null;
  weekly_pressure: Partial<Record<Domain, { streak: number; extra_penalty: number }>>;
  dynamic_state?: DynamicState | null;
  paused: boolean;
  supersedes?: string | null;
}

export interface ModifyAlternative {
  moves: Array<{ block_id: string; new_start?: string; new_end?: string; kind?: "drop" }>;
  projected_completion: number;
  tradeoff: string;
  rationale: string;
}

export interface ModifyResponse {
  outcome: "alternatives" | "escalation";
  alternatives: ModifyAlternative[];
  message?: string;
  plan_id?: string;
}

export interface Insight {
  id: string;
  text: string;
  suggestion?: string | null;
  domain?: Domain | null;
  created_at: string;
}

export interface Pattern {
  pattern_id: string;
  domain: Domain;
  text: string;
  confidence: number;
  evidence_count: number;
  status: string;
  updated_at: string;
}

export interface CheckinBlockSummary {
  block_id: string;
  title: string;
  kind: string;
  score: number;
  penalty: number;
  reasons: string[];
  note: string;
  why: string;
  suggestion: string;
}

export interface CheckinSummary {
  plan_id: string;
  plan_date: string;
  total_penalty: number;
  max_penalty: number;
  per_block: CheckinBlockSummary[];
  overall: {
    motivation?: string;
    top_suggestions?: string[];
  };
}

export interface CheckinResponse {
  checkin_id: string;
  insight: Insight;
  summary: CheckinSummary | null;
}

export interface WeeklyReview {
  week: string;
  metrics: { adherence: number; domain_trends: Partial<Record<Domain, string>> };
  penalty_summary: {
    net_penalty_total: number;
    by_domain: Partial<Record<Domain, number>>;
    rewards_total: number;
    weekly_extra: Partial<Record<Domain, number>>;
    top_violations: Array<{ rule_id: string; count: number; avg_severity: number }>;
    difficulty_changes: Array<{ domain: Domain; from: Difficulty; to: Difficulty; on: string }>;
  };
  key_patterns: string[];
  strategy_options: Strategy[];
}

export interface PlanSummary {
  plan_id: string;
  plan_date: string;
  status: string;
  iterations: number;
  turn_count: number;
  created_at?: string | null;
  accepted_at?: string | null;
}

export interface NegotiationTurn {
  turn: number;
  agent: "planner" | "constraint" | "negotiator" | "reflection" | "execution";
  output?: Record<string, unknown> | null;
  latency_ms?: number | null;
  tokens_in?: number | null;
  tokens_out?: number | null;
  created_at?: string | null;
  // Convenience fields surfaced by some agents in `output`.
  violations?: unknown[];
  proposals?: unknown[];
  status?: string;
  notes?: string;
}

export interface NegotiationTranscript {
  plan_id: string;
  turns: NegotiationTurn[];
}

// ---------------------------------------------------------------------------
// Chat / Assistant
// ---------------------------------------------------------------------------

export type ChatRole = "user" | "assistant" | "tool" | "system";

export interface ChatTurn {
  id: string;
  role: ChatRole;
  content: string;
  tool_call?: { name: string; args: Record<string, unknown> } | null;
  tool_result?: Record<string, unknown> | null;
  created_at: string;
}

export interface Conversation {
  id: string;
  user_id: string;
  plan_id: string | null;
  title: string | null;
  summary: string | null;
  created_at: string;
  updated_at: string;
  turns: ChatTurn[];
}

export interface ConversationSummaryItem {
  id: string;
  title: string | null;
  plan_id: string | null;
  updated_at: string;
  last_message_preview: string | null;
}

export interface SendMessageResponse {
  user_turn: ChatTurn;
  assistant_turn: ChatTurn;
  tool_turn: ChatTurn | null;
  proposed_plan_id: string | null;
}

export interface OnboardingResponse {
  user_id: string;
  domains: Domain[];
  goals: Goal[];
  constraints: Constraint[];
  preview_plan: PlanToday;
}
