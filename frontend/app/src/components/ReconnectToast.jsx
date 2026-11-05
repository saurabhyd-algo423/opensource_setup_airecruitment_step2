// ReconnectToast.jsx — informational banner for refresh and session resumption.
export default function ReconnectToast({ snapshot, actions }) {
  const { reconnectToastVisible, reconnectToastMessage } = snapshot;

  return (
    <div
      id="reconnect-toast"
      className={`reconnect-toast${reconnectToastVisible ? '' : ' hidden'}`}
    >
      <div className="toast-content">
        <span id="reconnect-toast-icon">ℹ️</span>
        <span id="reconnect-toast-msg">{reconnectToastMessage}</span>
      </div>
      <button className="toast-close-btn" onClick={actions.dismissReconnectToast}>&times;</button>
    </div>
  );
}