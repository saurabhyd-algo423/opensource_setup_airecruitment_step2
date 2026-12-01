// CandidatePipVideo.jsx — picture-in-picture preview of the candidate's own
// webcam feed, overlaid on the avatar panel during the interview.
export default function CandidatePipVideo({
  snapshot,
  camVideoRef,
  isListening = false,
  micLevel = 0,
}) {
  const clampedMicLevel = Math.max(4, Math.min(100, Number(micLevel) || 0));

  return (
    <div id="candidate-pip" style={{ display: snapshot.candidatePipVisible ? 'block' : 'none' }}>
      <video id="cam-video" ref={camVideoRef} autoPlay playsInline muted />
      <div id="pip-cam-dot" />
      <div id="pip-label">You</div>
      {isListening && (
        <div className="bot-vol" aria-hidden="true">
          <svg
            className="bot-vol-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <rect x="9" y="3" width="6" height="11" rx="3" />
            <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
          </svg>
          <div className="bot-vol-track">
            <div
              className="bot-vol-fill"
              style={{ width: `${clampedMicLevel}%` }}
            />
          </div>
        </div>
      )}
    </div>
  );
}
