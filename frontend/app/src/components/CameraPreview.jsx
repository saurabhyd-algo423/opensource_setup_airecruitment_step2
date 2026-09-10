// CameraPreview.jsx — webcam preview shown on the pre-interview SetupScreen
// so candidates can confirm their camera works before starting.
export default function CameraPreview({ snapshot, setupCamVideoRef }) {
  return (
    <div id="setup-cam-wrap">
      <video id="setup-cam-video" ref={setupCamVideoRef} autoPlay playsInline muted
        style={{ display: snapshot.camOn ? 'block' : 'none' }} />
      <div id="setup-cam-placeholder" style={{ display: snapshot.camOn ? 'none' : 'flex' }}>
        <svg width="36" height="36" fill="none" stroke="currentColor" strokeWidth="1.5" viewBox="0 0 24 24">
          <path d="M23 7l-7 5 7 5V7z" />
          <rect x="1" y="5" width="15" height="14" rx="2" />
        </svg>
        <span>Camera preview</span>
      </div>
      <div id="setup-cam-status" style={{ display: snapshot.camOn ? 'flex' : 'none' }}>
        <div id="setup-cam-live-dot" />
        <span>LIVE</span>
      </div>
    </div>
  );
}
