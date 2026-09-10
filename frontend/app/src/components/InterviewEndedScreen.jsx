// InterviewEndedScreen.jsx — final "thank you" screen shown once
// snapshot.uiState becomes 'ended' (interview completed or ended manually).
export default function InterviewEndedScreen({ snapshot }) {
  return (
    <div id="interview-ended-screen" style={{ display: snapshot.uiState === 'ended' ? 'flex' : 'none' }}>
      <div id="interview-ended-card">
        <div id="interview-ended-icon">
          <svg width="40" height="40" fill="none" stroke="currentColor" strokeWidth="2.5" viewBox="0 0 24 24">
            <path d="M20 6L9 17l-5-5" />
          </svg>
        </div>
        <h2>Interview Ended</h2>
        <p>Thank you for participating in the interview.</p>
        <p>Your responses have been successfully submitted.</p>
        <p>Our recruitment team will review your interview and contact you regarding the next steps.</p>
      </div>
    </div>
  );
}
