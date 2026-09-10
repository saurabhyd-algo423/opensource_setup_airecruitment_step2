// Timer.jsx — shows the running interview clock (text/visibility driven by
// engine snapshot; the actual countdown/count-up logic lives in InterviewEngine.js).
export default function Timer({ snapshot }) {
  return (
    <div id="timer" style={{ display: snapshot.timerVisible ? 'block' : 'none' }}>
      {snapshot.timerText}
    </div>
  );
}
