// WarnToast.jsx — bottom non-blocking toast shown on lockdown violations 1
// and 2 (tab-lockdown.js). Stays visible until the candidate resumes
// fullscreen, exits, or the Grace Window expires and the interview auto-ends.
export default function WarnToast({ snapshot, actions }) {
  if (!snapshot.lockdownToastVisible) return null;
  return (
    <div id="warnToast">
      <div className="toastTop">
        <span className="toastTitle">{snapshot.lockdownToastTitle}</span>
        <span className="toastTimer">{snapshot.lockdownToastTimerText}</span>
      </div>
      <div className="toastBody">{snapshot.lockdownToastBody}</div>
      <div className="toastBtns">
        <button className="resume" onClick={actions.resumeLockdownFullscreen}>Resume Fullscreen</button>
        <div className="toastBtnsRow">
          <button className="exit" onClick={actions.exitViaLockdownToast}>Exit Interview</button>
        </div>
      </div>
      <div className="toastBar">
        <div className="toastBarFill" style={{ width: `${snapshot.lockdownToastBarPct}%` }} />
      </div>
    </div>
  );
}