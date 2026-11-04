// RecordingBadge.jsx — small "REC" pill shown while the interview session
// (audio/video capture via mediaRecorderModule.js) is actively recording.
export default function RecordingBadge({ snapshot, children }) {
  return (
    <div id="rec-badge" className="rec" style={{ display: snapshot.recBadgeVisible ? 'flex' : 'none' }}>
      <b id="rec-dot" aria-hidden="true" />
      <span>REC</span>
      {children}
    </div>
  );
}
