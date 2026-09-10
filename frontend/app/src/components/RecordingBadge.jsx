// RecordingBadge.jsx — small "REC" pill shown while the interview session
// (audio/video capture via mediaRecorderModule.js) is actively recording.
export default function RecordingBadge({ snapshot }) {
  return (
    <div id="rec-badge" style={{ display: snapshot.recBadgeVisible ? 'flex' : 'none' }}>
      <div id="rec-dot" />
      <span>REC</span>
    </div>
  );
}
