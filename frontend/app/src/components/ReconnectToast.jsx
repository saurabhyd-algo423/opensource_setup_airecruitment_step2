// ReconnectToast.jsx — informational banner shown when a session resumes
// after a reconnect (data.is_resumed), with a severity-based style: 'info'
// (plain resume), 'flagged' (reconnect_count >= 2), 'hard-stop' (no
// auto-dismiss), or 'conflict'.
export default function ReconnectToast({ snapshot, actions }) {
  const { reconnectToastVisible, reconnectToastMessage, reconnectToastType } = snapshot;
  const icon = reconnectToastType === 'flagged' ? '⚠️'
    : reconnectToastType === 'hard-stop' ? '🛑'
    : reconnectToastType === 'conflict' ? '🔒'
    : 'ℹ️';

  return (
    <div
      id="reconnect-toast"
      className={`reconnect-toast${reconnectToastType && reconnectToastType !== 'info' ? ' ' + reconnectToastType : ''}${reconnectToastVisible ? '' : ' hidden'}`}
    >
      <div className="toast-content">
        <span id="reconnect-toast-icon">{icon}</span>
        <span id="reconnect-toast-msg">{reconnectToastMessage}</span>
      </div>
      <button className="toast-close-btn" onClick={actions.dismissReconnectToast}>&times;</button>
    </div>
  );
}