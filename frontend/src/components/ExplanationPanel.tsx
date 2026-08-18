import { Explanation } from "../api";

export function ExplanationPanel({ data }: { data: Explanation }) {
  return (
    <section className="panel">
      <h2>Why did the agent do this?</h2>
      <p className="question">{data.question}</p>
      <div className={`banner ${data.explanation.kind}`}>
        <span>{data.explanation.kind === "derived" ? "DERIVED EXPLANATION" : "INSUFFICIENT EVIDENCE"}</span>
        <p>{data.explanation.text}</p>
      </div>
      <h3>Recorded facts</h3>
      <ul>
        {data.recorded_facts.map((fact, i) => (
          <li key={i}>
            <span className="fact-tag">RECORDED FACT</span> {JSON.stringify(fact)}
          </li>
        ))}
      </ul>
      <h3>Alternatives considered</h3>
      <p>Selected: {JSON.stringify(data.alternatives.selected)}</p>
      <p>Rejected: {JSON.stringify(data.alternatives.rejected)}</p>
      <h3>Permission outcome</h3>
      <p>{JSON.stringify(data.permission)}</p>
      {data.gaps.length > 0 && (
        <>
          <h3>Gaps</h3>
          <ul>
            {data.gaps.map((gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
