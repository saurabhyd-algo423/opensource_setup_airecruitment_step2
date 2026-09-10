// AvatarPanel.jsx — main video surface for the AI interviewer avatar's
// WebRTC stream (see avatarSession.js), with a placeholder before it connects.
export default function AvatarPanel({ snapshot, avatarVideoRef }) {
  return (
    <div id="avatar-bg" className="fullwidth">
      <div id="avatar-placeholder" style={{ display: snapshot.avatarVideoVisible ? 'none' : 'flex' }}>
        <svg width="80" height="80" fill="none" stroke="currentColor" strokeWidth="1.2" viewBox="0 0 24 24">
          <circle cx="12" cy="8" r="4" />
          <path d="M4 20c0-4 3.6-7 8-7s8 3 8 7" />
        </svg>
        <p>Avatar will appear here<br />after you start the interview</p>
      </div>
      <video id="avatar-video" ref={avatarVideoRef} autoPlay playsInline
        style={{ display: snapshot.avatarVideoVisible ? 'block' : 'none' }} />
    </div>
  );
}
