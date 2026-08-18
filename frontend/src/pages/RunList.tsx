import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, RunSummary } from "../api";

function formatCost(value: number | null) {
  if (value === null || value === undefined) return "—";
  return `~$${value.toFixed(4)} est.`;
}

function formatDuration(ms: number | null) {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

export function RunList() {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [metrics, setMetrics] = useState<Record<string, unknown> | null>(null);

  const load = async (params: URLSearchParams) => {
    try {
      const [list, summary] = await Promise.all([api.runs(params), api.metrics()]);
      setRuns(list.runs);
      setMetrics(summary);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "backend unavailable");
    }
  };

  useEffect(() => {
    void load(new URLSearchParams());
  }, []);

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    for (const key of ["agent", "status", "session_id", "run_id", "tool", "from", "to"]) {
      const value = String(form.get(key) || "").trim();
      if (value) params.set(key, value);
    }
    void load(params);
  };

  return (
    <main className="page">
      <section className="metrics">
        <article>
          <span>Runs</span>
          <strong>{String(metrics?.run_count ?? "—")}</strong>
        </article>
        <article>
          <span>Estimated cost (sum)</span>
          <strong>
            {metrics?.estimated_cost_usd_sum == null
              ? "—"
              : formatCost(metrics.estimated_cost_usd_sum as number)}
          </strong>
        </article>
        <article>
          <span>Avg latency</span>
          <strong>
            {metrics?.avg_latency_ms == null ? "—" : formatDuration(metrics.avg_latency_ms as number)}
          </strong>
        </article>
      </section>
      <p className="hint">Costs are caller-supplied estimates, not invoices.</p>
      <form className="filters" onSubmit={onSubmit}>
        <input name="run_id" placeholder="Run ID" />
        <input name="agent" placeholder="Agent" />
        <input name="status" placeholder="Status" />
        <input name="tool" placeholder="Tool" />
        <input name="session_id" placeholder="Session" />
        <input name="from" type="datetime-local" />
        <input name="to" type="datetime-local" />
        <button type="submit">Filter</button>
      </form>
      {error && <p className="error">{error}</p>}
      <table className="runs">
        <thead>
          <tr>
            <th>Run ID</th>
            <th>Agent</th>
            <th>Goal</th>
            <th>Status</th>
            <th>Duration</th>
            <th>Steps</th>
            <th>Tool calls</th>
            <th>Est. cost</th>
            <th>Started</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={run.run_id}>
              <td>
                <Link to={`/runs/${run.run_id}`}>{run.run_id}</Link>
              </td>
              <td>{run.agent_id}</td>
              <td>{run.goal}</td>
              <td>
                <span className={`status status-${run.status}`}>{run.status}</span>
              </td>
              <td>{formatDuration(run.total_latency_ms)}</td>
              <td>{run.step_count}</td>
              <td>{run.tool_call_count}</td>
              <td>{formatCost(run.estimated_cost_usd)}</td>
              <td>{run.started_at ? new Date(run.started_at).toLocaleString() : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </main>
  );
}
