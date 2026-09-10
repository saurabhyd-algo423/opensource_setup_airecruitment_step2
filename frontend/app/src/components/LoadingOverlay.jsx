// LoadingOverlay.jsx — full-screen spinner + status message shown while the
// engine is busy (connecting avatar, waiting on STT/TTS, etc).
export default function LoadingOverlay({ snapshot }) {
  return (
    <div id="overlay" style={{ display: snapshot.overlayVisible ? 'flex' : 'none' }}>
      <div className="spinner" />
      <span id="overlay-msg">{snapshot.overlayMsg}</span>
    </div>
  );
}
