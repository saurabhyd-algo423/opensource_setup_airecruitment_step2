import CameraPreview from './CameraPreview';
import CandidateIdForm from './CandidateIdForm';
import GuidelinesCard from './GuidelinesCard';

// SetupScreen.jsx — pre-interview screen: camera/mic preview + toggles,
// candidate ID entry, and guidelines. Shown until snapshot.uiState leaves 'setup'.
export default function SetupScreen({ snapshot, refs, actions }) {
  return (
    <div id="setup-screen" style={{ display: snapshot.uiState === 'setup' ? 'flex' : 'none' }}>
      <div id="setup-container">
        <div id="setup-card">
          <h2>AI-Interviewer</h2>
          <p className="hint">Enter your Candidate ID from the Mail.</p>

          <CameraPreview
            snapshot={snapshot}
            setupCamVideoRef={refs.setupCamVideoRef}
          />

          <div id="setup-btn-row">
            <button id="setup-cam-btn" className={snapshot.setupCamBtnActive ? 'active' : ''} onClick={actions.toggleSetupCamera}>
              <svg width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                <path d="M23 7l-7 5 7 5V7z" />
                <rect x="1" y="5" width="15" height="14" rx="2" ry="2" />
              </svg>
              <span id="setup-cam-btn-txt">{snapshot.camOn ? 'Disable Camera' : 'Enable Camera'}</span>
            </button>

            <button id="setup-mic-btn" className={snapshot.setupMicBtnActive ? 'active' : ''} onClick={actions.toggleSetupMic}>
              <svg width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                <rect x="9" y="2" width="6" height="11" rx="3" />
                <path d="M5 10a7 7 0 0 0 14 0M12 19v3M8 22h8" />
              </svg>
              <span id="setup-mic-btn-txt">{snapshot.setupMicBtnActive ? 'Disable Microphone' : 'Enable Microphone'}</span>
            </button>
          </div>

          {(!snapshot.camOn || !snapshot.micOn) && (
            <div id="setup-media-hint" className="field-error-msg">
              Please enable your camera and microphone to join the interview.
            </div>
          )}

          <div id="setup-mic-indicator" className={snapshot.setupMicIndicatorActive ? 'active' : ''}>
            <div id="setup-mic-wave"><span></span><span></span><span></span><span></span></div>
            <span>Microphone active — audio detected</span>
          </div>

          <CandidateIdForm snapshot={snapshot} onStart={actions.requestStartInterview} />
        </div>

        <GuidelinesCard />
      </div>
    </div>
  );
}
