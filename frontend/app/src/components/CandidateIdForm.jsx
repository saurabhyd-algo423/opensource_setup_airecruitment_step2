import { useEffect, useState } from 'react';
import { RESUME_ID_STORAGE_KEY, SESSION_ID_STORAGE_KEY } from '../engine/InterviewEngine.js';

// CandidateIdForm.jsx — candidate-ID input + "Join & Start Interview" button;
// owns its own local input/error state, gated on camera+mic being enabled.
//
// On mount, restores the candidate ID from a ?resume_id=/?id= URL param or
// from sessionStorage (a refresh mid-interview), and — if a session was
// already underway in this tab — swaps the button label to "Resume
// Interview" (mirrors the vanilla initIdValidation() IIFE).
function getInitialResumeId() {
  const urlParams = new URLSearchParams(window.location.search);
  const qId = urlParams.get('resume_id') || urlParams.get('id');
  if (qId) return qId.trim();
  const saved = sessionStorage.getItem(RESUME_ID_STORAGE_KEY);
  return saved ? saved.trim() : '';
}

export default function CandidateIdForm({ snapshot, onStart }) {
  const [resumeId, setResumeId] = useState(getInitialResumeId);
  const [submitting, setSubmitting] = useState(false);
  const [locallyCleared, setLocallyCleared] = useState(false);
  const [resuming] = useState(() => Boolean(sessionStorage.getItem(SESSION_ID_STORAGE_KEY)));

  // Typing again clears a prior error state (same UX as the original
  // input-listener that called clearIdError() on every keystroke).
  useEffect(() => { setLocallyCleared(false); }, [snapshot.idError]);

  const idError = locallyCleared ? '' : snapshot.idError;

  function handleChange(e) {
    const value = e.target.value;
    setResumeId(value);
    if (value.trim()) {
      sessionStorage.setItem(RESUME_ID_STORAGE_KEY, value.trim());
      setLocallyCleared(true);
    }
  }

  async function handleStart() {
    // SetupScreen shows a persistent hint above whenever camera/mic are off —
    // this is just the functional gate, no separate message needed here.
    if (!snapshot.camOn || !snapshot.micOn) return;
    setSubmitting(true);
    try {
      await onStart(resumeId);
    } catch (_) {
      // engine already surfaced the failure via snapshot.setupError / idError
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <div className="field-group">
        <label className="field-label" htmlFor="resume-id-input">Candidate ID</label>
        <div className="id-input-wrap">
          <input
            id="resume-id-input"
            className={`id-input${idError ? ' input-error' : ''}`}
            type="text"
            placeholder="e.g. Aashay_Vaidya_f6b8b2e8-3b31-4879-99a8-5d3b7248bf84"
            autoComplete="off"
            spellCheck={false}
            value={resumeId}
            onChange={handleChange}
          />
          <span id="id-error-icon" style={{ display: idError ? 'flex' : 'none' }}>
            <svg width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="8" x2="12" y2="12.5" />
              <line x1="12" y1="16" x2="12.01" y2="16" />
            </svg>
          </span>
        </div>
        <div id="id-field-error" className="field-error-msg" style={{ display: idError ? 'block' : 'none' }}>
          {idError}
        </div>
      </div>

      {snapshot.setupError && (
        <div id="setup-error" className="setup-error">{snapshot.setupError}</div>
      )}

      <button
        id="start-btn"
        className="btn-primary"
        disabled={!resumeId.trim() || submitting}
        onClick={handleStart}
      >
        <svg width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.5" viewBox="0 0 24 24">
          <polygon points="5,3 19,12 5,21" />
        </svg>
        <span id="start-btn-label">{resuming ? 'Resume Interview' : 'Join & Start Interview'}</span>
      </button>
    </>
  );
}