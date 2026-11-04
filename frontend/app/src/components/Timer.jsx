// Timer.jsx — shows the running interview clock (text/visibility driven by
// engine snapshot; the actual countdown/count-up logic lives in InterviewEngine.js).
export default function Timer({ snapshot }) {
  return (
    <span id="timer" className="tm" style={{ display: snapshot.timerVisible ? 'inline' : 'none' }}>
      {snapshot.timerText}
    </span>
  );
}
