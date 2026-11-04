// LockOverlay.jsx — terminal, non-dismissable overlay shown when tab-lockdown
// auto-ends the interview (violation cap reached, Grace Window expired, or
// the candidate chose to exit via the warning toast).
export default function LockOverlay({ snapshot }) {
  if (!snapshot.lockdownOverlayVisible) return null;
  const candidateExit = snapshot.lockdownOverlayMsg === 'You chose to exit the interview.';

  return (
    <div
      id="lockOverlay"
      className={candidateExit ? 'lockOverlay--success' : ''}
      style={{ display: 'flex' }}
    >
      <div id="lockOverlayCard">
        <div id="lockOverlayIcon">
          {candidateExit ? (
            <svg width="28" height="28" fill="none" stroke="currentColor" strokeWidth="2.5" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M20 6L9 17l-5-5" />
            </svg>
          ) : '⛔'}
        </div>
        <h2 id="lockOverlayTitle">
          {candidateExit ? 'Interview completed' : snapshot.lockdownOverlayTitle}
        </h2>
        <p id="lockOverlayMsg">
          {candidateExit
            ? 'You have successfully completed the interview. It has been submitted to HR for evaluation.'
            : snapshot.lockdownOverlayMsg}
        </p>
      </div>
    </div>
  );
}