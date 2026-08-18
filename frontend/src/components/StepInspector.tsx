export function StepInspector({ data }: { data: Record<string, unknown> }) {
  const rows: Array<[string, unknown]> = [
    ["step type", data.step_type],
    ["timestamp", data.timestamp],
    ["duration_ms", data.duration_ms],
    ["agent", data.agent_id],
    ["tool", data.tool],
    ["operation", data.operation],
    ["decision summary", data.decision_summary],
    ["reason", data.reason],
    ["authorization", data.authorization_result],
    ["input metadata", data.input_metadata],
    ["output metadata", data.output_metadata],
    ["estimated cost", data.estimated_cost_usd],
    ["status", data.status],
    ["errors", data.errors],
    ["related steps", data.related_step_ids],
  ];
  return (
    <section className="panel">
      <h2>Step inspector</h2>
      <dl className="inspector">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              {value == null || value === ""
                ? "—"
                : typeof value === "object"
                  ? JSON.stringify(value)
                  : String(value)}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
