// EndInterviewButton.jsx — lets the candidate manually end the interview
// early; onClick is wired to the engine's end-interview flow.
export default function EndInterviewButton({ snapshot, onClick }) {
  return (
    <button id="end-interview-btn" onClick={onClick} style={{ display: snapshot.endBtnVisible ? 'flex' : 'none' }}>
      <svg width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2.5" viewBox="0 0 24 24">
        <line x1="18" y1="6" x2="6" y2="18" />
        <line x1="6" y1="6" x2="18" y2="18" />
      </svg>
      End Interview
    </button>
  );
}
