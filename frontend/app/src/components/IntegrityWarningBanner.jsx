// IntegrityWarningBanner.jsx — gentle, non-accusatory banner shown when the
// camera integrity monitor (engine/integrityMonitor.js) detects a sustained
// no-face / multiple-faces / gaze-away condition. Purely advisory — it never
// changes interview flow, it only informs the candidate.
export default function IntegrityWarningBanner({ snapshot }) {
  if (!snapshot.integrityWarningVisible) return null;
  return (
    <div id="integrity-warning">{snapshot.integrityWarningText}</div>
  );
}