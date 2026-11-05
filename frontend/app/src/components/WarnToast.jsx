// WarnToast.jsx — non-blocking reminder shown after fullscreen exits or tab switches.
export default function WarnToast({ snapshot, actions }) {
  if (!snapshot.lockdownToastVisible) return null;
  return (
    <div id="warnToast" role="status" aria-live="polite">
      <div className="toastTop">
        <span className="toastTitle">{snapshot.lockdownToastTitle}</span>
        <button
          className="toastClose"
          aria-label="Dismiss fullscreen reminder"
          onClick={actions.dismissLockdownWarning}
        >
          &times;
        </button>
      </div>
      <div className="toastBody">{snapshot.lockdownToastBody}</div>
      <div className="toastBtns">
        <button className="resume" onClick={actions.resumeLockdownFullscreen}>Return to Fullscreen</button>
      </div>
    </div>
  );
}