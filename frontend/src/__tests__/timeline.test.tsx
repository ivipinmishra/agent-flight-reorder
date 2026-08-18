import { render, screen } from "@testing-library/react";
import { TimelineView } from "../components/Timeline";
import { ExplanationPanel } from "../components/ExplanationPanel";
import { TimelineStep } from "../api";

const steps: TimelineStep[] = [
  {
    step_id: "s1",
    step_type: "USER_GOAL",
    started_at: "2026-08-18T10:15:02.000Z",
    duration_ms: null,
    status: "ok",
    summary: "Change reservation",
    display: "Change reservation",
    parent_step_id: null,
    failure_kind: null,
    estimated_cost_usd: null,
  },
  {
    step_id: "s2",
    step_type: "ACTION",
    started_at: "2026-08-18T10:15:06.000Z",
    duration_ms: 824,
    status: "success",
    summary: "GET reservation",
    display: "GET reservation",
    parent_step_id: null,
    failure_kind: null,
    estimated_cost_usd: 0.0041,
  },
];

test("renders timeline types", () => {
  render(<TimelineView steps={steps} selectedId="s1" onSelect={() => undefined} />);
  expect(screen.getByTestId("timeline").textContent).toContain("USER GOAL");
  expect(screen.getByTestId("timeline").textContent).toContain("GET reservation");
});

test("labels derived vs recorded", () => {
  render(
    <ExplanationPanel
      data={{
        question: "Why did the agent call reservation_api?",
        explanation: {
          kind: "derived",
          text: "The agent called reservation_api because recorded reason.",
          insufficient_evidence: false,
        },
        recorded_facts: [{ field: "reason", value: "recorded reason" }],
        alternatives: { selected: { tool: "reservation_api" }, rejected: [] },
        permission: { decision: "allowed" },
        evidence: [],
        gaps: [],
      }}
    />,
  );
  expect(screen.getByText("DERIVED EXPLANATION")).toBeTruthy();
  expect(screen.getByText("RECORDED FACT")).toBeTruthy();
});
