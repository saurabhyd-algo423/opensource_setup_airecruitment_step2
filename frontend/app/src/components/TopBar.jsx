// TopBar.jsx — app title bar plus the connection/interview status badge.
export default function TopBar({ snapshot }) {
  return (
    <div id="topbar">
      <h1>🎙 AI-Interviewer</h1>
      <span id="status-badge" className={snapshot.statusClass}>{snapshot.statusText}</span>
    </div>
  );
}
