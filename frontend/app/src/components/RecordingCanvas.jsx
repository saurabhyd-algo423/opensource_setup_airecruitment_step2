// RecordingCanvas.jsx — offscreen canvas that mediaRecorderModule.js draws
// each composited frame (avatar + candidate PIP) onto for MediaRecorder capture.
export default function RecordingCanvas({ recCanvasRef }) {
  return <canvas id="rec-canvas" ref={recCanvasRef} width={1280} height={720} />;
}
