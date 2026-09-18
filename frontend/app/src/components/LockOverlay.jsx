// LockOverlay.jsx — terminal, non-dismissable overlay shown when tab-lockdown
// auto-ends the interview (violation cap reached, Grace Window expired, or
// the candidate chose to exit via the warning toast).
export default function LockOverlay({ snapshot }) {
  if (!snapshot.lockdownOverlayVisible) return null;
  return (
    <div id="lockOverlay" style={{ display: 'flex' }}>
      <div id="lockOverlayCard">
        <div id="lockOverlayIcon">⛔</div>
        <h2 id="lockOverlayTitle">{snapshot.lockdownOverlayTitle}</h2>
        <p id="lockOverlayMsg">{snapshot.lockdownOverlayMsg}</p>
      </div>
    </div>
  );
}