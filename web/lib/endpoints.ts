// Thin per-endpoint helpers. Keep these dumb — one function per route.
import { apiFetch, newIdemKey } from "./api";
import type {
  CheckinResponse, Conversation, ConversationSummaryItem, Goal, Insight, MeProfile, ModifyResponse,
  OnboardingResponse, Pattern, PlanSummary, PlanToday, RulesByDomain, NegotiationTranscript,
  SendMessageResponse, WeeklyReview, Outcome, Domain, Difficulty, Strategy, NotificationFrequency,
  CalendarEvent, Constraint, UserMetric,
} from "./types";

// ----- Auth -----
export interface AuthResponse {
  user_id: string;
  token: string;
  onboarding_done: boolean;
  email: string;
  name: string | null;
}

export const signup = (body: { email: string; password: string; name?: string }) =>
  apiFetch<AuthResponse>("/auth/signup", { method: "POST", body, skipAuth: true });
export const login = (body: { email: string; password: string }) =>
  apiFetch<AuthResponse>("/auth/login", { method: "POST", body, skipAuth: true });
export const authMe = () => apiFetch<AuthResponse>("/auth/me");
// Revokes the current token server-side (Redis-backed) so it can't
// authenticate again even if it leaks after sign-out. Best-effort — the
// caller still clears local storage regardless of whether this succeeds.
export const logout = () => apiFetch<void>("/auth/logout", { method: "POST" });

// ----- Onboarding -----
export interface OnboardingPayload {
  domains: Domain[];
  difficulty: Partial<Record<Domain, Difficulty>>;
  reality: {
    wake_time?: string | null;
    work_hours?: { start: string; end: string } | null;
    ideal_weight_kg?: number | null;
    preferred_workout_bucket?: "morning" | "midday" | "evening" | null;
    budget_monthly?: number | null;
    bodyweight_kg?: number | null;
    calorie_target?: number | null;
    fixed_commitments: Array<{ label: string; rrule?: string; start: string; end: string }>;
  };
  past_behavior: {
    breakers: string[];
    peak_times: string[];
    tried_before?: string | null;
  };
  goals_freetext: Partial<Record<Domain, string>>;
}

export const submitOnboarding = (p: OnboardingPayload) =>
  apiFetch<OnboardingResponse>("/onboarding", { method: "POST", body: p });

// ----- Me / Settings -----
export const getMe = () => apiFetch<MeProfile>("/me");
export const patchMe = (patch: Partial<{
  name: string;
  wake_time: string;
  sleep_window: { start: string; end: string };
  notification_frequency: NotificationFrequency;
  difficulty: Partial<Record<Domain, Difficulty>>;
}>) => apiFetch<MeProfile>("/me", { method: "PATCH", body: patch });

export const setPause = (paused_until: string | null) =>
  apiFetch<{ paused_until: string | null }>("/me/pause", { method: "POST", body: { paused_until } });

// ----- Plans -----
export const getToday = () => apiFetch<PlanToday>("/plans/today");
export const listPlans = (params?: { since?: string; until?: string; status?: string }) =>
  apiFetch<{ items: PlanSummary[] }>("/plans", { query: params });
export const getPlan = (planId: string) =>
  apiFetch<{ plan_id: string; plan_date: string; status: string;
    blocks: unknown[]; decisions: unknown[]; iterations: number; supersedes?: string | null }>(
    `/plans/${planId}`,
  );
export const generatePlan = (body: { horizon: "day" | "week"; date: string; strategy_hint?: Strategy; dry_run?: boolean }) =>
  apiFetch<PlanToday>("/plans/generate", { method: "POST", body });
export const modifyPlan = (planId: string, body: { block_id: string; reason_hint?: string; user_note?: string }) =>
  apiFetch<ModifyResponse>(`/plans/${planId}/modify`, { method: "POST", body });
export const acceptPlan = (planId: string, body: { alternative_index: number }) =>
  apiFetch<PlanToday>(`/plans/${planId}/accept`, { method: "POST", body });
export const getNegotiation = (planId: string) =>
  apiFetch<NegotiationTranscript>(`/plans/${planId}/negotiation`);

// ----- Tasks -----
export const logTask = (taskId: string, outcome: Outcome, note?: string) =>
  apiFetch<unknown>(`/tasks/${taskId}/log`, {
    method: "POST",
    body: { outcome, note: note ?? null, logged_at: new Date().toISOString() },
    idempotencyKey: newIdemKey(),
  });

// ----- Reflection -----
export interface ExistingCheckin {
  checkin_id: string;
  date: string;
  energy: number | null;
  mood: number | null;
  answers: Array<{ q: string; block_id?: string; a: string }>;
  freetext: string | null;
}
export const getTodayCheckin = () =>
  apiFetch<ExistingCheckin | null>("/checkins/today");

export const submitCheckin = (body: {
  date: string;
  energy: number;
  mood: number;
  answers: Array<{ q: string; block_id?: string; a: string }>;
  freetext?: string | null;
}) => apiFetch<CheckinResponse>("/checkins", { method: "POST", body });

export const getLatestInsight = () => apiFetch<Insight>("/insights/latest");
export const listInsights = (cursor?: string, limit = 20) =>
  apiFetch<{ items: Insight[]; next_cursor?: string | null }>("/insights", { query: { cursor, limit } });
export const getPatterns = (domain?: Domain, min_confidence = 0.5) =>
  apiFetch<{ items: Pattern[]; cold_start?: boolean }>("/patterns", { query: { domain, min_confidence } });

// ----- Weekly -----
export const getWeeklyReview = (week?: string) =>
  apiFetch<WeeklyReview>("/weekly/review", { query: { week } });
export const setStrategy = (week: string, choice: Strategy) =>
  apiFetch<unknown>("/weekly/strategy", { method: "POST", body: { week, choice } });

// ----- Rules -----
export const getRules = (domain?: Domain) =>
  apiFetch<RulesByDomain | RulesByDomain[]>("/rules", { query: { domain } });
export const patchRule = (ruleId: string, body: { disabled: boolean; reason?: string | null }) =>
  apiFetch<{ rule_id: string; disabled: boolean; updated_at: string }>(`/rules/${ruleId}`, { method: "PATCH", body });

// ----- Goals / Constraints / Calendar / Metrics -----
export const listGoals = () => apiFetch<Goal[]>("/goals");
export const createGoal = (body: { domain: Domain; text: string; active?: boolean }) =>
  apiFetch<Goal>("/goals", { method: "POST", body });
export const patchGoal = (id: string, body: Partial<{ text: string; active: boolean }>) =>
  apiFetch<Goal>(`/goals/${id}`, { method: "PATCH", body });
export const deleteGoal = (id: string) => apiFetch<void>(`/goals/${id}`, { method: "DELETE" });

export const listConstraints = () => apiFetch<Constraint[]>("/constraints");
export const createConstraint = (body: { kind: string; value: unknown; hard?: boolean; confirmed_hard?: boolean }) =>
  apiFetch<Constraint>("/constraints", { method: "POST", body });
export const deleteConstraint = (id: string) => apiFetch<void>(`/constraints/${id}`, { method: "DELETE" });

export const listCalendarEvents = () => apiFetch<CalendarEvent[]>("/calendar/events");
export const createCalendarEvent = (body: { label: string; rrule?: string; starts_at: string; ends_at: string }) =>
  apiFetch<CalendarEvent>("/calendar/events", { method: "POST", body });

export const listMetrics = (limit = 20) => apiFetch<UserMetric[]>("/metrics", { query: { limit } });
export const createMetric = (body: { effective_date: string; bodyweight_kg?: number; calorie_target?: number }) =>
  apiFetch<UserMetric>("/metrics", { method: "POST", body });

// ----- Chat / Assistant -----
export const listConversations = () =>
  apiFetch<{ items: ConversationSummaryItem[] }>("/conversations");
export const getConversation = (id: string) =>
  apiFetch<Conversation>(`/conversations/${id}`);
export const createConversation = (body: { plan_id?: string | null; title?: string | null }) =>
  apiFetch<Conversation>("/conversations", { method: "POST", body });
export const deleteConversation = (id: string) =>
  apiFetch<void>(`/conversations/${id}`, { method: "DELETE" });
export const sendMessage = (id: string, text: string) =>
  apiFetch<SendMessageResponse>(`/conversations/${id}/messages`,
    { method: "POST", body: { text } });

// ----- Push -----
export const subscribePush = (body: { endpoint: string; keys: { p256dh: string; auth: string }; user_agent?: string }) =>
  apiFetch<{ subscription_id: string }>("/push/subscribe", { method: "POST", body });
export const unsubscribePush = (id: string) =>
  apiFetch<void>(`/push/subscribe/${id}`, { method: "DELETE" });
