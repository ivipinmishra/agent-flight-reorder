import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, Explanation, Timeline, TimelineStep } from "../api";
import { TimelineView } from "../components/Timeline";
import { StepInspector } from "../components/StepInspector";
import { ExplanationPanel } from "../components/ExplanationPanel";

export function RunDetail() {
  const { runId } = useParams();
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [selected, setSelected] = useState<TimelineStep | null>(null);
  const [inspector, setInspector] = useState<Record<string, unknown> | null>(null);
  const [explanation, setExplanation] = useState<Explanation | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!runId) return;
    api
      .timeline(runId)
      .then((data) => {
        setTimeline(data);
        setSelected(data.steps[0] ?? null);
      })
      .catch((err: Error) => setError(err.message));
  }, [runId]);

  useEffect(() => {
    if (!runId || !selected) return;
    void api.step(runId, selected.step_id).then(setInspector);
    if (["ACTION", "TOOL_SELECTED", "PERMISSION_CHECK"].includes(selected.step_type)) {
      void api.explanation(runId, selected.step_id).then(setExplanation);
    } else {
      setExplanation(null);
    }
  }, [runId, selected]);

  if (error) return <p className="error">{error}</p>;
  if (!timeline) return <p className="page">Loading…</p>;

  const duration =
    timeline.total_latency_ms == null ? "—" : `${(timeline.total_latency_ms / 1000).toFixed(1)} sec`;
  const cost =
    timeline.estimated_cost_usd == null ? "—" : `~$${timeline.estimated_cost_usd.toFixed(4)} estimated`;

  return (
    <main className="page detail">
      <p>
        <Link to="/">← All runs</Link>
      </p>
      <header className="run-header">
        <div>
          <p className="eyebrow">Execution</p>
          <h1>{timeline.run_id.replace(/^run_/, "#")}</h1>
        </div>
        <dl>
          <div>
            <dt>Status</dt>
            <dd>
              <span className={`status status-${timeline.status}`}>{timeline.status}</span>
            </dd>
          </div>
          <div>
            <dt>Agent</dt>
            <dd>{timeline.agent_id}</dd>
          </div>
          <div>
            <dt>Duration</dt>
            <dd>{duration}</dd>
          </div>
          <div>
            <dt>Estimated cost</dt>
            <dd>{cost}</dd>
          </div>
        </dl>
        <p className="goal">{timeline.goal}</p>
      </header>
      <div className="detail-grid">
        <TimelineView steps={timeline.steps} selectedId={selected?.step_id} onSelect={setSelected} />
        <aside>
          {inspector && <StepInspector data={inspector} />}
          {explanation && <ExplanationPanel data={explanation} />}
        </aside>
      </div>
    </main>
  );
}
