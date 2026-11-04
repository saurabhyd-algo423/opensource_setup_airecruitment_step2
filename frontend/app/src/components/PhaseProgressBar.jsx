// PhaseProgressBar.jsx — shows which interview phase is active (e.g.
// intro/technical/behavioral) and progress through it.
export default function PhaseProgressBar({ snapshot }) {
  return (
    <footer id="phase-bar" style={{ display: snapshot.phaseBarVisible ? 'block' : 'none' }}>
      <div id="phase-name">{snapshot.phaseName}</div>
      <div className="bar" id="phase-progress">
        <div id="phase-fill" style={{ width: `${snapshot.phasePct}%` }} />
      </div>
    </footer>
  );
}
