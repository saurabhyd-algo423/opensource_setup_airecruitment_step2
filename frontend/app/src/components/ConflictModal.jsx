// ConflictModal.jsx — shown when the backend reports this session is already
// active in another tab/device (409 / conflict:true from startInterview or
// the sessionStatus poll). "Check & Resume" re-attempts with the same
// candidate ID; "Close" just dismisses so the candidate can act elsewhere.
export default function ConflictModal({ snapshot, actions }) {
  return (
    <div id="conflict-modal" className={snapshot.conflictModalVisible ? 'visible' : ''} aria-hidden={!snapshot.conflictModalVisible}>
      <div id="conflict-card" role="dialog" aria-modal="true" aria-labelledby="conflict-title">
        <div id="conflict-icon" aria-hidden="true">!</div>
        <h2 id="conflict-title">Session Already Active</h2>
        <p id="conflict-modal-message">{snapshot.conflictModalMessage}</p>
        <div className="conflict-actions">
          <button className="btn-primary" onClick={actions.retryStartInterviewFromConflict}>Check &amp; Resume Interview</button>
          <button className="conflict-close" onClick={actions.closeConflictModal}>Close</button>
        </div>
      </div>
    </div>
  );
}