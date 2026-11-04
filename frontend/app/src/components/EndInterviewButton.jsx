// EndInterviewButton.jsx — lets the candidate manually end the interview
// early; onClick is wired to the engine's end-interview flow.
export default function EndInterviewButton({ snapshot, onClick }) {
  return (
    <button id="end-interview-btn" onClick={onClick} style={{ display: snapshot.endBtnVisible ? 'flex' : 'none' }}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M12 3v8M6.3 6.7a8 8 0 1 0 11.4 0" />
      </svg>
      End interview
    </button>
  );
}
