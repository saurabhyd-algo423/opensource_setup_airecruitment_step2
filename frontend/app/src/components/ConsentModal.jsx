import { useEffect, useState } from 'react';

/**
 * ConsentModal.jsx — Interview Monitoring & Consent modal.
 * Shown when the candidate clicks "Join & Start Interview" (after camera/mic
 * checks pass). The "Agree & continue" button stays disabled until the
 * candidate checks the consent checkbox.
 *
 * Props:
 *   snapshot — engine snapshot (consentModalVisible: bool)
 *   actions  — { confirmConsent, declineConsent }
 */
export default function ConsentModal({ snapshot, actions }) {
  const [checked, setChecked] = useState(false);

  // Reset checkbox whenever the modal opens so fresh consent is required
  // on every appearance (e.g. if candidate declines and tries again).
  useEffect(() => {
    if (snapshot.consentModalVisible) {
      setChecked(false);
    }
  }, [snapshot.consentModalVisible]);

  return (
    <div
      className={`modal-overlay${snapshot.consentModalVisible ? ' show' : ''}`}
      id="consentModal"
      aria-hidden={!snapshot.consentModalVisible}
    >
      <div className="consent-card" role="dialog" aria-modal="true" aria-labelledby="consent-modal-title">

        {/* ── Header ─────────────────────────────────────────────── */}
        <div className="card-header">
          <h3 id="consent-modal-title">Interview Monitoring &amp; Consent</h3>
          <p className="subtext">
            Please review the following before you begin. This explains what will be monitored during your interview.
          </p>
        </div>

        {/* ── Item: Camera ────────────────────────────────────────── */}
        <div className="item">
          <div className="item-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M23 7l-7 5 7 5V7z"></path>
              <rect x="1" y="5" width="15" height="14" rx="2"></rect>
            </svg>
          </div>
          <div className="item-body">
            <h4>Camera</h4>
            <p>
              Your camera remains on for the full interview. The system verifies that your face is visible and that no other person appears in frame. Sustained periods of looking away or an undetected face are recorded; brief movements are not flagged.
            </p>
          </div>
        </div>

        {/* ── Item: Screen / Fullscreen ───────────────────────────── */}
        <div className="item">
          <div className="item-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="3" width="18" height="18" rx="2"></rect>
              <path d="M9 3v18"></path>
            </svg>
          </div>
          <div className="item-body">
            <h4>Screen</h4>
            <p>
              You are required to remain in fullscreen mode during the interview to maintain a consistent assessment environment. Switching tabs, minimizing the window, or exiting fullscreen is monitored for review. These signals are used to support interview quality and continuity and are not used to raise formal violations or automatically end the session.
            </p>
          </div>
        </div>

        {/* ── Item: Connection / Reconnection ─────────────────────── */}
        <div className="item">
          <div className="item-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M5 12.55a11 11 0 0 1 14.08 0"></path>
              <path d="M1.42 9a16 16 0 0 1 21.16 0"></path>
              <path d="M8.53 16.11a6 6 0 0 1 6.95 0"></path>
              <line x1="12" y1="20" x2="12.01" y2="20"></line>
            </svg>
          </div>
          <div className="item-body">
            <h4>Connection</h4>
            <p>
              If your connection drops or the page refreshes, you may rejoin the interview as needed. Temporary interruptions are tracked to support continuity of the assessment and to help us resume the session without disruption. No automatic termination is triggered solely by reconnection activity.
            </p>
          </div>
        </div>

        {/* ── Item: Recording & data use ───────────────────────────── */}
        <div className="item">
          <div className="item-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="3"></circle>
              <path d="M20.4 14.5a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V20a2 2 0 0 1-4 0v-.09a1.65 1.65 0 0 0-1.08-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H4a2 2 0 0 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V4a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H20a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"></path>
            </svg>
          </div>
          <div className="item-body">
            <h4>Recording &amp; data use</h4>
            <p>
              Monitoring events, including timestamps, categories, and durations, are logged and reviewed by recruiters as part of your evaluation, in accordance with AlgoAnalytics's privacy policy.
            </p>
          </div>
        </div>

        {/* ── Recording note ───────────────────────────────────────── */}
        <div className="recording-note" role="note">
          <strong>Note:</strong> Your video and audio will be recorded and stored as part of this interview.
        </div>

        {/* ── Consent block ────────────────────────────────────────── */}
        <div className="consent-block">
          <label className="checkbox-row" htmlFor="consentCheckbox">
            <input
              id="consentCheckbox"
              type="checkbox"
              checked={checked}
              onChange={(e) => setChecked(e.target.checked)}
            />
            <span>
              I have read and understood the above. I consent to video and audio recording and acknowledge that my interview may be monitored for assessment and quality purposes.
            </span>
          </label>

          {/* ── Action buttons ──────────────────────────────────────── */}
          <div className="modal-actions">
            <button
              id="declineBtn"
              className="btn-secondary"
              onClick={actions.declineConsent}
            >
              Decline
            </button>
            <button
              id="agreeBtn"
              className="btn-primary"
              disabled={!checked}
              onClick={actions.confirmConsent}
            >
              Agree &amp; continue
            </button>
          </div>

          {/* ── Footer note ─────────────────────────────────────────── */}
          <p className="footer-note">
            If you do not consent, you will not be able to proceed with the interview.<br />
            For questions or accessibility concerns, contact <a href="mailto:hr@algoanalytics.com">hr@algoanalytics.com</a>.
          </p>
        </div>

      </div>
    </div>
  );
}
