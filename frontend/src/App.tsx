import { Link, Navigate, Route, Routes } from "react-router-dom";
import { RunList } from "./pages/RunList";
import { RunDetail } from "./pages/RunDetail";

export default function App() {
  return (
    <div className="app-shell">
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand-mark" />
          Agent Flight Recorder
        </Link>
        <p className="tagline">A black box recorder for AI agents.</p>
      </header>
      <Routes>
        <Route path="/" element={<RunList />} />
        <Route path="/runs/:runId" element={<RunDetail />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </div>
  );
}
