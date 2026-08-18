export type RunSummary = {
  run_id: string;
  agent_id: string | null;
  goal: string | null;
  status: string;
  started_at: string | null;
  total_latency_ms: number | null;
  estimated_cost_usd: number | null;
  step_count: number;
  tool_call_count: number;
  session_id: string | null;
  tools_used: string[];
};

export type TimelineStep = {
  step_id: string;
  step_type: string;
  started_at: string | null;
  duration_ms: number | null;
  status: string | null;
  summary: string | null;
  display: string;
  tool?: string | null;
  parent_step_id: string | null;
  failure_kind: string | null;
  estimated_cost_usd: number | null;
};

export type Timeline = {
  run_id: string;
  status: string;
  agent_id: string | null;
  goal: string | null;
  started_at: string | null;
  total_latency_ms: number | null;
  estimated_cost_usd: number | null;
  steps: TimelineStep[];
};

export type Explanation = {
  question: string;
  explanation: {
    kind: "derived" | "insufficient";
    text: string;
    insufficient_evidence: boolean;
  };
  recorded_facts: Array<Record<string, unknown>>;
  alternatives: {
    selected: Record<string, unknown> | null;
    rejected: Array<Record<string, unknown>>;
  };
  permission: Record<string, unknown> | null;
  evidence: Array<Record<string, unknown>>;
  gaps: string[];
};

const json = async <T>(path: string): Promise<T> => {
  const response = await fetch(path);
  if (!response.ok) {
    throw new Error(`${response.status} ${path}`);
  }
  return response.json() as Promise<T>;
};

export const api = {
  runs: (params: URLSearchParams) => json<{ runs: RunSummary[] }>(`/api/v1/runs?${params}`),
  run: (id: string) => json<RunSummary>(`/api/v1/runs/${id}`),
  timeline: (id: string) => json<Timeline>(`/api/v1/runs/${id}/timeline`),
  step: (runId: string, stepId: string) => json<Record<string, unknown>>(`/api/v1/runs/${runId}/steps/${stepId}`),
  explanation: (runId: string, stepId: string) =>
    json<Explanation>(`/api/v1/runs/${runId}/steps/${stepId}/explanation`),
  metrics: () => json<Record<string, unknown>>("/api/v1/metrics/summary"),
};
