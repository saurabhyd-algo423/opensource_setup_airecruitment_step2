// CandidatePipVideo.jsx — picture-in-picture preview of the candidate's own
// webcam feed, overlaid on the avatar panel during the interview.
export default function CandidatePipVideo({ snapshot, camVideoRef }) {
  return (
    <div id="candidate-pip" style={{ display: snapshot.candidatePipVisible ? 'block' : 'none' }}>
      <video id="cam-video" ref={camVideoRef} autoPlay playsInline muted />
      <div id="pip-cam-dot" />
      <div id="pip-label">You</div>
    </div>
  );
}
