// InterviewEndedScreen.jsx — success screen shown once the interview is complete.
export default function InterviewEndedScreen({ snapshot }) {
  const ending = snapshot.uiState === 'ending';
  const recordingFailed = Boolean(snapshot.recordingUploadError);
  return (
    <div id="interview-ended-screen" style={{ display: ending || snapshot.uiState === 'ended' ? 'flex' : 'none' }}>
      <div
        id="interview-ended-card"
        style={recordingFailed ? {
          borderColor: 'rgba(185, 28, 28, .4)',
          boxShadow: '0 0 0 1px rgba(185, 28, 28, .12), 0 8px 28px rgba(47, 94, 168, .12)',
        } : undefined}
      >
        <div
          id="interview-ended-icon"
          style={recordingFailed ? {
            background: '#fef2f2',
            color: '#b91c1c',
            fontSize: '2rem',
            fontWeight: 700,
          } : undefined}
        >
          {recordingFailed ? '!' : (
            <svg width="40" height="40" fill="none" stroke="currentColor" strokeWidth="2.5" viewBox="0 0 24 24">
              <path d="M20 6L9 17l-5-5" />
            </svg>
          )}
        </div>
        <h2>
          {ending
            ? 'Ending interview...'
            : recordingFailed
            ? 'Interview completed with an upload issue'
            : 'Interview completed'}
        </h2>
        <p>
          {ending
            ? "Your interview has ended. We're securing your recording and submitting your session. Please keep this tab open briefly."
            : recordingFailed
            ? snapshot.recordingUploadError
            : 'You have successfully completed the interview. It has been submitted to HR for evaluation.'}
        </p>
      </div>
    </div>
  );
}
