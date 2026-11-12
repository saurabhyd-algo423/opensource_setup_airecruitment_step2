// InterviewEndedScreen.jsx — success screen shown once the interview is complete.
export default function InterviewEndedScreen({ snapshot }) {
  const ending = snapshot.uiState === 'ending';
  return (
    <div id="interview-ended-screen" style={{ display: ending || snapshot.uiState === 'ended' ? 'flex' : 'none' }}>
      <div id="interview-ended-card">
        <div id="interview-ended-icon">
          <svg width="40" height="40" fill="none" stroke="currentColor" strokeWidth="2.5" viewBox="0 0 24 24">
            <path d="M20 6L9 17l-5-5" />
          </svg>
        </div>
        <h2>
          {ending ? 'Ending interview...' : 'Interview completed'}
        </h2>
        <p>
          {ending
            ? "Your interview has ended. We're securing your recording and submitting your session. Please keep this tab open briefly."
            : 'You have successfully completed the interview. It has been submitted to HR for evaluation.'}
        </p>
      </div>
    </div>
  );
}
