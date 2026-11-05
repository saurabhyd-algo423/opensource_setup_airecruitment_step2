import {
  INTEGRITY_DETECT_INTERVAL_MS, INTEGRITY_NO_FACE_MS, INTEGRITY_MULTI_FACE_MS,
  INTEGRITY_AWAY_YAW_DEG, INTEGRITY_AWAY_MS, INTEGRITY_WARN_COOLDOWN_MS,
} from './constants.js';

/**
 * integrityMonitor.js — client-side camera integrity monitoring using
 * MediaPipe Face Landmarker, ported from the vanilla integrity-monitor.js.
 * Follows the same "sustained duration, not a single frame" pattern as
 * silenceWatch.js: nothing fires on one bad frame, only after the condition
 * holds for a threshold window, so a normal glance or thinking pause never
 * triggers a flag.
 *
 * Runs on the SAME camera stream already used for the interview
 * (engine.refs.camVideo) — no new camera permission, no video ever leaves
 * the browser. Everything here is advisory: it only shows the candidate a
 * banner (via engine.setSnapshot) and posts a flag for the recruiter via
 * engine.api.integrityFlag. It never changes interview flow or session state.
 *
 * Lifecycle: engine._startIntegrityMonitor() after the camera is confirmed
 * on (mirrors integrityMonitor.start(sessionId) in the original); engine.
 * _stopIntegrityMonitor() in finishInterview() (mirrors .stop()).
 */
export function attachIntegrityMonitor(engine) {
  let landmarker = null;
  let detectTimer = null;
  let running = false;

  // Sustained-duration counters — reset to 0 the instant the condition
  // clears, same pattern as engine._silenceCumulMs.
  let noFaceMs = 0;
  let multiFaceMs = 0;
  let awayMs = 0;
  let activeFlags = { no_face: false, multiple_faces: false, gaze_away: false };
  let conditionBaselineReady = false;

  // Cooldown tracking so the same condition doesn't re-warn every tick
  // while it remains true.
  let lastWarnAt = { no_face: 0, multiple_faces: 0, gaze_away: 0 };
  let warningHideTimer = null;

  /* ── Model loading — self-hosted, served from our own /mediapipe/ and
     /models/ public assets, not a third-party CDN (see note below). Tries
     the GPU delegate first (fast path); some machines have no WebGL2 or a
     locked-down/virtualized GPU (common on managed/VDI interview machines),
     where GPU init throws — fall back to CPU so the monitor still runs. ──── */
  async function _loadModel() {
    const base = import.meta.env.BASE_URL; // respects Vite's configured `base`
    const vision = await import(/* @vite-ignore */ `${base}mediapipe/vision_bundle.mjs`);
    const fileset = await vision.FilesetResolver.forVisionTasks(`${base}mediapipe/wasm`);

    const makeOptions = (delegate) => ({
      baseOptions: {
        modelAssetPath: `${base}models/face_landmarker.task`,
        delegate,
      },
      runningMode: 'VIDEO',
      numFaces: 3, // >1 lets us detect the "multiple faces" case, not just presence
      outputFacialTransformationMatrixes: true,
      outputFaceBlendshapes: false, // not needed for head-pose-only detection
    });

    try {
      landmarker = await vision.FaceLandmarker.createFromOptions(fileset, makeOptions('GPU'));
      console.log('[Integrity] Face Landmarker loaded (GPU delegate)');
    } catch (gpuErr) {
      console.warn('[Integrity] GPU delegate failed, falling back to CPU:', gpuErr.message || gpuErr);
      landmarker = await vision.FaceLandmarker.createFromOptions(fileset, makeOptions('CPU'));
      console.log('[Integrity] Face Landmarker loaded (CPU delegate)');
    }
  }

  /* ── Approximate head-pose (yaw) from the 4x4 transformation matrix ──
     Coarse approximation, sufficient for a threshold-based "looking away"
     signal — not precise gaze tracking. */
  function _yawDegreesFromMatrix(matrixData) {
    const m00 = matrixData[0], m02 = matrixData[8];
    const yawRad = Math.atan2(-m02, m00);
    return yawRad * (180 / Math.PI);
  }

  /* ── One detection tick ─────────────────────────────────────────── */
  function _tick() {
    const videoEl = engine.refs.camVideo?.current;
    if (!running || !videoEl || videoEl.readyState < 2) return;

    const now = performance.now();
    let result;
    try {
      result = landmarker.detectForVideo(videoEl, now);
    } catch (e) {
      console.warn('[Integrity] detection error:', e);
      return;
    }

    const faces = result.faceLandmarks ? result.faceLandmarks.length : 0;

    // ── Sustained gaze/head-pose away (only meaningful with exactly one face) ──
    let lookingAway = false;
    if (faces === 1 && result.facialTransformationMatrixes?.[0]) {
      const yaw = _yawDegreesFromMatrix(result.facialTransformationMatrixes[0].data);
      lookingAway = Math.abs(yaw) >= INTEGRITY_AWAY_YAW_DEG;
    }

    noFaceMs = _updateCondition('no_face', faces === 0, noFaceMs, INTEGRITY_NO_FACE_MS);
    multiFaceMs = _updateCondition('multiple_faces', faces >= 2, multiFaceMs, INTEGRITY_MULTI_FACE_MS);
    awayMs = _updateCondition('gaze_away', lookingAway, awayMs, INTEGRITY_AWAY_MS);
    conditionBaselineReady = true;
  }

  function _updateCondition(flagType, condition, durationMs, thresholdMs) {
    if (!condition) {
      if (activeFlags[flagType] || !conditionBaselineReady) {
        activeFlags[flagType] = false;
        _sendIntegrityFlag(flagType, 0, false);
      }
      return 0;
    }

    const updatedDuration = durationMs + INTEGRITY_DETECT_INTERVAL_MS;
    if (updatedDuration >= thresholdMs && !activeFlags[flagType]) {
      activeFlags[flagType] = true;
      _maybeWarn(flagType);
      _sendIntegrityFlag(flagType, Math.round(updatedDuration), true);
    }
    return updatedDuration;
  }

  /* ── Show a warning with the existing cooldown, independently of logging ── */
  function _maybeWarn(flagType) {
    const now = Date.now();
    if (now - (lastWarnAt[flagType] || 0) < INTEGRITY_WARN_COOLDOWN_MS) return;
    lastWarnAt[flagType] = now;

    _showIntegrityWarning(flagType);
  }

  /* ── On-screen warning banner — driven through the snapshot, same as
     every other piece of UI state, instead of manual DOM manipulation. ── */
  const _MESSAGES = {
    no_face: "We can't see you clearly — please make sure you're visible in frame.",
    multiple_faces: 'It looks like more than one person may be visible — please continue the interview alone.',
    gaze_away: 'Just a reminder to stay focused on the screen during the interview.',
  };

  function _showIntegrityWarning(flagType) {
    engine.setSnapshot({ integrityWarningVisible: true, integrityWarningText: _MESSAGES[flagType] || 'Please stay visible during the interview.' });
    if (warningHideTimer) clearTimeout(warningHideTimer);
    warningHideTimer = setTimeout(() => {
      engine.setSnapshot({ integrityWarningVisible: false });
    }, 5000);
  }

  /* ── Report the flag to the backend (fire-and-forget, same pattern as
     notifyInterrupt) — the backend fills in session/phase context itself ── */
  function _sendIntegrityFlag(flagType, durationMs, active) {
    engine.api.integrityFlag({
      session_id: engine.sessionId,
      flag_type: flagType,
      duration_ms: durationMs,
      active,
    });
  }

  /* ── Public API (mixed onto the engine) ─────────────────────────── */
  async function _startIntegrityMonitor() {
    const videoEl = engine.refs.camVideo?.current;
    if (!videoEl) {
      console.warn('[Integrity] camVideo ref not set — monitor not started');
      return;
    }
    try {
      if (!landmarker) await _loadModel();
      running = true;
      noFaceMs = multiFaceMs = awayMs = 0;
      activeFlags = { no_face: false, multiple_faces: false, gaze_away: false };
      conditionBaselineReady = false;
      detectTimer = setInterval(_tick, INTEGRITY_DETECT_INTERVAL_MS);
      console.log('[Integrity] Monitoring started');
    } catch (e) {
      console.error('[Integrity] Failed to start:', e);
    }
  }

  function _stopIntegrityMonitor() {
    running = false;
    if (detectTimer) { clearInterval(detectTimer); detectTimer = null; }
    if (warningHideTimer) { clearTimeout(warningHideTimer); warningHideTimer = null; }
    for (const [flagType, isActive] of Object.entries(activeFlags)) {
      if (isActive) _sendIntegrityFlag(flagType, 0, false);
    }
    activeFlags = { no_face: false, multiple_faces: false, gaze_away: false };
    engine.setSnapshot({ integrityWarningVisible: false });
    console.log('[Integrity] Monitoring stopped');
  }

  return { _startIntegrityMonitor, _stopIntegrityMonitor };
}