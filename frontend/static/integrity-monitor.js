/* ════════════════════════════════════════════════════════════════════
   integrity-monitor.js
   ════════════════════════════════════════════════════════════════════
   Client-side camera integrity monitoring using MediaPipe Face Landmarker.
   Runs entirely in the browser on the SAME camera stream already used for
   the interview (document.getElementById('cam-video')) — no new camera
   permission, no video ever leaves the browser.

   Detects :
     - No face in frame (camera blocked / candidate left)
     - Multiple faces in frame
     - Sustained head-pose away from screen (approximate gaze proxy)

   Design mirrors the existing silence-watch pattern in interview.js:
   nothing fires on a single bad frame — only after a SUSTAINED duration,
   so a normal glance or thinking pause never triggers anything.

   Usage (called from interview.js):
     integrityMonitor.start(sessionId);   // after camera is confirmed on
     integrityMonitor.stop();             // in finishInterview()

   Everything here is advisory — it only warns the candidate and logs a
   flag for the recruiter. It never changes interview flow or session state.
   ════════════════════════════════════════════════════════════════════ */

const integrityMonitor = (() => {

  // ── Tunable thresholds — mirrors the silence-watch style of "wait for
  //    a sustained pattern before acting", not a single-frame reaction ──
  const DETECT_INTERVAL_MS   = 500;    // how often we run detection (2 fps is enough)
  const NO_FACE_THRESHOLD_MS = 5000;   // sustained no-face before flagging
  const MULTI_FACE_THRESHOLD_MS = 2000; // multiple faces is higher-confidence, shorter threshold
  const AWAY_YAW_THRESHOLD_DEG  = 28;  // head-turn angle considered "looking away"
  const AWAY_THRESHOLD_MS    = 8000;   // sustained away-gaze before flagging
  const WARNING_COOLDOWN_MS  = 30000;  // don't re-warn for the same issue within this window

  let sessionId   = null;
  let videoEl     = null;
  let landmarker  = null;
  let detectTimer = null;
  let running     = false;

  // Sustained-duration counters (reset to 0 the instant the condition clears —
  // same pattern as _silenceCumulMs in interview.js)
  let noFaceMs    = 0;
  let multiFaceMs = 0;
  let awayMs      = 0;

  // Cooldown tracking so we don't spam a warning every 500ms while a
  // condition remains true
  let lastWarnAt = { no_face: 0, multiple_faces: 0, gaze_away: 0 };

  /* ── Model loading ──────────────────────────────────────────────── */
  async function _loadModel() {
    // Self-hosted — served from our own /static/vendor/mediapipe/, not a
    // third-party CDN. This removes jsdelivr and Google's storage servers
    // from the live interview's dependency chain entirely: if this feature
    // fails to load, it now only ever fails because OUR server is down,
    // same reliability guarantee as interview.js itself.
    const vision = await import("/static/mediapipe/vision_bundle.mjs");
    const fileset = await vision.FilesetResolver.forVisionTasks(
      "/static/mediapipe/wasm"
    );
    landmarker = await vision.FaceLandmarker.createFromOptions(fileset, {
      baseOptions: {
        modelAssetPath: "/static/models/face_landmarker.task",
        delegate: "GPU",
      },
      runningMode: "VIDEO",
      numFaces: 3, // >1 lets us detect the "multiple faces" case, not just presence
      outputFacialTransformationMatrixes: true,
      outputFaceBlendshapes: false, // not needed for head-pose-only detection
    });
    console.log("[Integrity] Face Landmarker loaded");
  }

  /* ── Approximate head-pose (yaw) from the 4x4 transformation matrix ──
     This is a coarse approximation, sufficient for a threshold-based
     "looking away" signal — not precise gaze tracking. */
  function _yawDegreesFromMatrix(matrixData) {
    // matrixData is a 16-value column-major 4x4 matrix (Float32Array)
    const m00 = matrixData[0], m02 = matrixData[8];
    const yawRad = Math.atan2(-m02, m00);
    return yawRad * (180 / Math.PI);
  }

  /* ── One detection tick ─────────────────────────────────────────── */
  function _tick() {
    if (!running || !videoEl || videoEl.readyState < 2) return;

    const now = performance.now();
    let result;
    try {
      result = landmarker.detectForVideo(videoEl, now);
    } catch (e) {
      console.warn("[Integrity] detection error:", e);
      return;
    }

    const faces = result.faceLandmarks ? result.faceLandmarks.length : 0;

    // ── No face ──
    if (faces === 0) {
      noFaceMs += DETECT_INTERVAL_MS;
    } else {
      noFaceMs = 0;
    }
    if (noFaceMs >= NO_FACE_THRESHOLD_MS) {
      _maybeFlag("no_face", noFaceMs);
    }

    // ── Multiple faces ──
    if (faces >= 2) {
      multiFaceMs += DETECT_INTERVAL_MS;
    } else {
      multiFaceMs = 0;
    }
    if (multiFaceMs >= MULTI_FACE_THRESHOLD_MS) {
      _maybeFlag("multiple_faces", multiFaceMs);
    }

    // ── Sustained gaze/head-pose away (only meaningful with exactly one face) ──
    if (faces === 1 && result.facialTransformationMatrixes && result.facialTransformationMatrixes[0]) {
      const yaw = _yawDegreesFromMatrix(result.facialTransformationMatrixes[0].data);
      if (Math.abs(yaw) >= AWAY_YAW_THRESHOLD_DEG) {
        awayMs += DETECT_INTERVAL_MS;
      } else {
        awayMs = 0;
      }
    } else {
      awayMs = 0;
    }
    if (awayMs >= AWAY_THRESHOLD_MS) {
      _maybeFlag("gaze_away", awayMs);
    }
  }

  /* ── Fire a warning + backend flag, respecting the cooldown ───────── */
  function _maybeFlag(flagType, durationMs) {
    const now = Date.now();
    if (now - (lastWarnAt[flagType] || 0) < WARNING_COOLDOWN_MS) return;
    lastWarnAt[flagType] = now;

    _showWarning(flagType);
    _sendFlag(flagType, Math.round(durationMs));
  }

  /* ── On-screen warning banner (Option A — gentle text, no accusation) ── */
  const _MESSAGES = {
    no_face:        "We can't see you clearly — please make sure you're visible in frame.",
    multiple_faces: "It looks like more than one person may be visible — please continue the interview alone.",
    gaze_away:      "Just a reminder to stay focused on the screen during the interview.",
  };

  function _ensureBanner() {
    let el = document.getElementById("integrity-warning");
    if (!el) {
      el = document.createElement("div");
      el.id = "integrity-warning";
      el.style.cssText = [
        "position:absolute", "top:16px", "left:50%", "transform:translateX(-50%)",
        "background:rgba(30,30,40,0.92)", "color:#fff", "padding:10px 18px",
        "border-radius:8px", "font:500 14px sans-serif", "z-index:9999",
        "max-width:80%", "text-align:center", "display:none",
        "transition:opacity 0.3s", "opacity:0",
      ].join(";");
      document.body.appendChild(el);
    }
    return el;
  }

  function _showWarning(flagType) {
    const el = _ensureBanner();
    el.textContent = _MESSAGES[flagType] || "Please stay visible during the interview.";
    el.style.display = "block";
    requestAnimationFrame(() => { el.style.opacity = "1"; });
    setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => { el.style.display = "none"; }, 350);
    }, 5000);
  }

  /* ── Report the flag to the backend (fire-and-forget, same pattern as
     notifyInterrupt) — the backend fills in session/phase context itself ── */
  function _sendFlag(flagType, durationMs) {
    fetch("/api/integrityFlag", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        flag_type: flagType,
        duration_ms: durationMs,
      }),
    }).catch((e) => console.warn("[Integrity] flag send failed:", e));
  }

  /* ── Public API ─────────────────────────────────────────────────── */
  async function start(sid) {
    sessionId = sid;
    videoEl = document.getElementById("cam-video");
    if (!videoEl) {
      console.warn("[Integrity] cam-video element not found — monitor not started");
      return;
    }
    try {
      if (!landmarker) await _loadModel();
      running = true;
      noFaceMs = multiFaceMs = awayMs = 0;
      detectTimer = setInterval(_tick, DETECT_INTERVAL_MS);
      console.log("[Integrity] Monitoring started");
    } catch (e) {
      console.error("[Integrity] Failed to start:", e);
    }
  }

  function stop() {
    running = false;
    if (detectTimer) { clearInterval(detectTimer); detectTimer = null; }
    const el = document.getElementById("integrity-warning");
    if (el) el.style.display = "none";
    console.log("[Integrity] Monitoring stopped");
  }

  // ── Separate, simpler signal: tab/window loses focus. Not tied to the
  //    camera at all, so it's registered once, independent of start()/stop(). ──
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden" && sessionId && running) {
      _showWarning("tab_switch");
      fetch("/api/reportViolation", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          violation_type: "tab_switch",
        }),
      }).then(res => {
        if (res.status === 403) {
          console.warn("[Integrity] Tab switch cap exceeded. Session closing.");
        }
      }).catch((e) => console.warn("[Integrity] tab switch report failed:", e));
    }
  });

  return { start, stop };
})();
