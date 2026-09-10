// MicStatusPill.jsx — mic state indicator (listening/muted/speaking) plus the
// live partial-transcript text streamed from sttRecognizer.js.
export default function MicStatusPill({ snapshot }) {
  return (
    <div id="mic-pill" className={snapshot.micPipActive ? 'pip-active' : ''}
      style={{ display: snapshot.micPillVisible ? 'flex' : 'none' }}>
      <div id="mic-dot" className={snapshot.micDotClass} />
      <span id="mic-status-txt">{snapshot.micText}</span>
      <span id="partial-txt">{snapshot.micPartial}</span>
    </div>
  );
}
