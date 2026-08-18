import { TimelineStep } from "../api";

export function TimelineView({
  steps,
  selectedId,
  onSelect,
}: {
  steps: TimelineStep[];
  selectedId?: string;
  onSelect: (step: TimelineStep) => void;
}) {
  return (
    <ol className="timeline" data-testid="timeline">
      {steps.map((step, index) => (
        <li key={step.step_id}>
          <button
            className={step.step_id === selectedId ? "step selected" : "step"}
            onClick={() => onSelect(step)}
            type="button"
          >
            <span className="step-type">{step.step_type.replaceAll("_", " ")}</span>
            <span className="step-display">{step.display || step.summary}</span>
            <span className="step-meta">
              {step.started_at ? new Date(step.started_at).toLocaleTimeString() : ""}
              {step.duration_ms != null ? ` · ${step.duration_ms} ms` : ""}
            </span>
          </button>
          {index < steps.length - 1 && <div className="connector" aria-hidden="true" />}
        </li>
      ))}
    </ol>
  );
}
