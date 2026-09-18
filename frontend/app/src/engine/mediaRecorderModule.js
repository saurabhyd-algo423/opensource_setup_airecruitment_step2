/**
 * mediaRecorderModule.js — composites avatar + candidate video/audio into one
 * recording, periodic background transcription saves, and the emergency-save
 * paths (tab hidden / hard close). Ported from interview.js's
 * `_buildRecordingStream()` / `startRecording()` / `_startBackgroundSaves()` /
 * `_emergencySaveAsync()` / `_emergencySaveSync()` / `stopAndUploadRecording()`.
 */
export function attachMediaRecorderModule(engine) {
  function _buildRecordingStream() {
    /*
     * VIDEO : candidate camera (mirrored, 1280x720 canvas @ 30 fps)
     * AUDIO : candidate mic  +  avatar voice  — both mixed together
     *
     * HOW AVATAR AUDIO IS CAPTURED
     * The avatar runs over WebRTC. pc.ontrack adds every incoming track
     * (video + audio) to avatarVideoEl.srcObject (a MediaStream).
     * We tap the audio tracks from that MediaStream using
     *   AudioContext.createMediaStreamSource(avatarStream)
     * and mix them with the candidate mic into one MediaStreamDestination.
     * createMediaElementSource() does NOT work on WebRTC <video> elements.
     */
    const canvas = engine.refs.recCanvas?.current;
    const ctx = canvas.getContext('2d');
    const camEl = engine.refs.camVideo?.current;
    const avatarEl = engine.refs.avatarVideo?.current;
    const W = canvas.width;   /* 1280 */
    const H = canvas.height;  /* 720  */

    /* 1. Canvas: candidate camera drawn at 30 fps */
    let _lastDraw = 0;
    const _targetMs = 1000 / 30;

    function drawFrame() {
      ctx.fillStyle = '#080a10';
      ctx.fillRect(0, 0, W, H);

      const camReady = engine.camOn
        && camEl
        && camEl.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA
        && camEl.videoWidth > 0;

      if (camReady) {
        ctx.save();
        ctx.translate(W, 0);
        ctx.scale(-1, 1);
        ctx.drawImage(camEl, 0, 0, W, H);
        ctx.restore();
      } else {
        ctx.fillStyle = '#14172a';
        ctx.fillRect(0, 0, W, H);
        ctx.fillStyle = '#3d4470';
        ctx.font = 'bold 18px Segoe UI, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('Candidate Camera Off', W / 2, H / 2 - 10);
        ctx.font = '13px Segoe UI, sans-serif';
        ctx.fillText('Video paused', W / 2, H / 2 + 18);
      }

      const ts = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
      ctx.fillStyle = 'rgba(232,234,246,.4)';
      ctx.font = '12px monospace';
      ctx.textAlign = 'right';
      ctx.fillText(ts, W - 12, H - 12);
      ctx.font = 'bold 11px Segoe UI, sans-serif';
      ctx.fillStyle = 'rgba(232,234,246,.5)';
      ctx.textAlign = 'left';
      ctx.fillText('CANDIDATE', 14, H - 12);
    }

    function rAFDraw(now) {
      if (now - _lastDraw >= _targetMs) { drawFrame(); _lastDraw = now; }
      engine.canvasDrawLoop = requestAnimationFrame(rAFDraw);
    }
    drawFrame();
    engine.canvasDrawLoop = requestAnimationFrame(rAFDraw);

    /* 2. Audio mixing: candidate mic + avatar voice */
    engine.recAudioCtx = new AudioContext({ sampleRate: 48000 });
    engine.recDestination = engine.recAudioCtx.createMediaStreamDestination();

    /* A. Candidate microphone */
    if (engine.micStream && engine.micStream.getAudioTracks().length > 0) {
      try {
        const micSrc = engine.recAudioCtx.createMediaStreamSource(engine.micStream);
        const micGain = engine.recAudioCtx.createGain();
        micGain.gain.value = 1.2;
        micSrc.connect(micGain);
        micGain.connect(engine.recDestination);
        console.log('[Recorder] Candidate mic connected');
      } catch (e) {
        console.warn('[Recorder] Mic connect failed:', e.message);
      }
    } else {
      console.warn('[Recorder] No mic audio tracks');
    }

    /* B. Avatar audio — tap WebRTC audio tracks from avatarEl.srcObject.
       We route through AudioContext so we can mix, and also reconnect to
       recAudioCtx.destination so the user still hears the avatar normally. */
    function _connectAvatarAudio() {
      const avatarStream = avatarEl ? avatarEl.srcObject : null;
      if (!(avatarStream instanceof MediaStream)) return false;
      const audioTracks = avatarStream.getAudioTracks();
      if (audioTracks.length === 0) return false;
      try {
        const avatarAudioOnly = new MediaStream(audioTracks);
        const avatarSrc = engine.recAudioCtx.createMediaStreamSource(avatarAudioOnly);
        const avatarGain = engine.recAudioCtx.createGain();
        avatarGain.gain.value = 1.0;
        avatarSrc.connect(avatarGain);
        avatarGain.connect(engine.recDestination);          /* into recording */
        avatarGain.connect(engine.recAudioCtx.destination); /* to speakers — still audible */
        console.log('[Recorder] Avatar audio connected (' + audioTracks.length + ' track/s)');
        return true;
      } catch (e) {
        console.warn('[Recorder] Avatar audio connect failed:', e.message);
        return false;
      }
    }

    /* Try immediately; avatar tracks may already be present */
    if (!_connectAvatarAudio()) {
      /* Tracks sometimes arrive a few seconds after video — retry every 500 ms */
      let _attempts = 0;
      const _retryId = setInterval(() => {
        _attempts++;
        if (_connectAvatarAudio() || _attempts >= 16) {
          clearInterval(_retryId);
          if (_attempts >= 16)
            console.warn('[Recorder] Avatar audio never arrived — mic-only recording');
        }
      }, 500);
    }

    /* 3. Combine canvas video + mixed audio */
    const combined = new MediaStream([
      ...canvas.captureStream(30).getVideoTracks(),
      ...engine.recDestination.stream.getAudioTracks(),
    ]);

    console.log('[Recorder] Stream ready — video:', combined.getVideoTracks().length,
      'audio:', combined.getAudioTracks().length);

    return combined;
  }

  function startRecording() {
    try {
      const stream = _buildRecordingStream();

      /* ── Choose best codec ───────────────────────────────────────────
         Priority: vp9 (better quality) → vp8 (wider support) → default.
         We explicitly set BOTH video AND audio bitrates.
         audioBitsPerSecond:128000  → 128 kbps Opus — clear speech + avatar audio
         videoBitsPerSecond:5000000 → 5 Mbps VP8/VP9 — eliminates pixel breakup    */
      const codecPrefs = [
        { mimeType: 'video/webm;codecs=vp9,opus', vbr: 5_000_000, abr: 128_000 },
        { mimeType: 'video/webm;codecs=vp8,opus', vbr: 5_000_000, abr: 128_000 },
        { mimeType: 'video/webm', vbr: 4_000_000, abr: 128_000 },
      ];
      const chosen = codecPrefs.find(p => MediaRecorder.isTypeSupported(p.mimeType))
        || { mimeType: '', vbr: 4_000_000, abr: 128_000 };

      engine.mediaRecorder = new MediaRecorder(stream, {
        ...(chosen.mimeType ? { mimeType: chosen.mimeType } : {}),
        videoBitsPerSecond: chosen.vbr,
        audioBitsPerSecond: chosen.abr,
      });
      engine.recordedChunks = [];

      /* Fix session timestamp once — used in the final recording blob name */
      const _n = new Date();
      engine._sessionTs =
        `${_n.getFullYear()}${String(_n.getMonth() + 1).padStart(2, '0')}${String(_n.getDate()).padStart(2, '0')}` +
        `_${String(_n.getHours()).padStart(2, '00')}${String(_n.getMinutes()).padStart(2, '00')}${String(_n.getSeconds()).padStart(2, '0')}`;

      engine.mediaRecorder.ondataavailable = e => { if (e.data.size > 0) engine.recordedChunks.push(e.data); };

      /* ── Chunk interval ──────────────────────────────────────────────
         100 ms chunks: small enough to avoid gap artefacts at seams,
         large enough not to overwhelm the ondataavailable handler.       */
      engine.mediaRecorder.start(100);

      engine.setSnapshot({ recBadgeVisible: true });
      console.log('[Recorder] Started —', chosen.mimeType || 'browser default',
        `| video: ${chosen.vbr / 1000}kbps | audio: ${chosen.abr / 1000}kbps`);

      /* Start periodic background saves now that recording is live */
      engine._startBackgroundSaves();
    } catch (err) {
      console.warn('[Recorder] Could not start:', err);
    }
  }

  /* ════════════════════════════════════════════════════════════════════
     BACKGROUND SAVES
     ════════════════════════════════════════════════════════════════════
     Every 30 s once recording starts: POST /api/saveTranscription
     (save_reason:"background"). Recording itself is NOT uploaded in
     background chunks — it accumulates in recordedChunks[] and is uploaded
     as one complete file on interview end or emergency save.
     ════════════════════════════════════════════════════════════════════ */
  function _startBackgroundSaves() {
    engine._bgSaveIv = setInterval(() => {
      if (!engine.sessionId || engine.STATE === 'idle' || engine.STATE === 'done') return;
      engine.api.saveTranscription(engine.sessionId, 'background')
        .then(d => console.log('[BgSave] Transcription ✓ turns:', d.turns_saved))
        .catch(e => console.warn('[BgSave] Transcription failed:', e));
    }, 30000);
    console.log('[BgSave] Background transcription saves started (30 s interval)');
  }

  function _stopBackgroundSaves() {
    clearInterval(engine._bgSaveIv); engine._bgSaveIv = null;
  }

  /* ════════════════════════════════════════════════════════════════════
     EMERGENCY SAVE — tab close / screen-off / power cut / network drop
     ════════════════════════════════════════════════════════════════════
     A) visibilitychange → hidden: page still alive, do a real async full save.
     B) beforeunload / pagehide: page dying, sendBeacon (transcription only,
        ~64KB limit) + best-effort keepalive fetch for the recording.
     ════════════════════════════════════════════════════════════════════ */
  async function _emergencySaveAsync() {
    if (!engine.sessionId || engine.STATE === 'idle' || engine.STATE === 'done') return;
    if (engine._emergencySaveLock) return;
    engine._emergencySaveLock = true;
    console.log('[Emergency] Tab hidden — async full save starting');

    if (engine.mediaRecorder && engine.mediaRecorder.state === 'recording') {
      await new Promise(resolve => {
        engine.mediaRecorder.onstop = resolve;
        try { engine.mediaRecorder.stop(); } catch (_) { resolve(); }
      });
      await new Promise(r => setTimeout(r, 150));
    }

    try {
      const d = await engine.api.saveTranscription(engine.sessionId, 'final');
      console.log('[Emergency] Transcription saved ✓ turns:', d.turns_saved, '| folder:', d.folder);
    } catch (e) {
      console.warn('[Emergency] Transcription save failed:', e);
    }

    if (engine.recordedChunks.length) {
      const mime = (engine.mediaRecorder && engine.mediaRecorder.mimeType) || 'video/webm';
      const fullBlob = new Blob(engine.recordedChunks, { type: mime });
      console.log(`[Emergency] Uploading full recording: ${(fullBlob.size / 1024 / 1024).toFixed(2)} MB`);
      const fd = new FormData();
      fd.append('session_id', engine.sessionId);
      fd.append('recording', fullBlob, `recording_${engine._sessionTs || 'unk'}.webm`);
      try {
        await engine.api.uploadRecording(fd);
        console.log('[Emergency] Recording uploaded ✓');
      } catch (e) {
        console.warn('[Emergency] Recording upload failed:', e);
      }
    } else {
      console.warn('[Emergency] No recording chunks to upload');
    }

    console.log('[Emergency] Async save complete');
  }

  function _emergencySaveSync() {
    if (!engine.sessionId || engine.STATE === 'idle' || engine._finishCalled) return;
    console.log('[Emergency] Hard close — sync beacon save');

    engine.api.disconnectBeacon(engine.sessionId, engine._getConnectionId());
    console.log('[Emergency] Disconnect beacon sent');

    engine.api.saveTranscriptionBeacon(engine.sessionId, 'final');
    console.log('[Emergency] Transcription beacon sent');

    if (engine.recordedChunks.length) {
      const mime = (engine.mediaRecorder && engine.mediaRecorder.mimeType) || 'video/webm';
      const fullBlob = new Blob(engine.recordedChunks, { type: mime });
      const fd = new FormData();
      fd.append('session_id', engine.sessionId);
      fd.append('recording', fullBlob, `recording_${engine._sessionTs || 'unk'}.webm`);
      engine.api.uploadRecording(fd, true).catch(() => { });
      console.log('[Emergency] Recording keepalive-fetch sent:', (fullBlob.size / 1024 / 1024).toFixed(2), 'MB');
    }
  }

  /* Register on every possible exit path — same as the original page-level listeners. */
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden' && !engine._finishCalled) {
      _emergencySaveAsync().catch(() => { });
    }
  });
  window.addEventListener('beforeunload', _emergencySaveSync);
  window.addEventListener('pagehide', _emergencySaveSync);

  /* ════════════════════════════════════════════════════════════════════
     STOP & FINAL UPLOAD  (normal end-interview path)
     ════════════════════════════════════════════════════════════════════ */
  function stopAndUploadRecording() {
    _stopBackgroundSaves();
    if (engine.canvasDrawLoop) { cancelAnimationFrame(engine.canvasDrawLoop); engine.canvasDrawLoop = null; }
    engine.setSnapshot({ recBadgeVisible: false });

    async function _uploadFullRecording() {
      if (!engine.sessionId || !engine.recordedChunks.length) {
        console.warn('[Recorder] No recording data to upload');
        return;
      }
      const mime = (engine.mediaRecorder && engine.mediaRecorder.mimeType) || 'video/webm';
      const fullBlob = new Blob(engine.recordedChunks, { type: mime });
      console.log(`[Recorder] Full recording: ${(fullBlob.size / 1024 / 1024).toFixed(2)} MB — uploading…`);

      const fd = new FormData();
      fd.append('session_id', engine.sessionId);
      fd.append('recording', fullBlob, `recording_${engine._sessionTs || 'final'}.webm`);
      try {
        const res = await engine.api.uploadRecording(fd);
        const data = await res.json();
        if (res.ok) {
          console.log(`[Recorder] Full recording uploaded ✓ → ${data.blob?.blob_url}`);
        } else {
          console.error('[Recorder] Full recording upload failed:', data.error || data);
        }
      } catch (err) {
        console.error('[Recorder] Full recording upload error:', err);
      }
    }

    if (!engine.mediaRecorder || engine.mediaRecorder.state === 'inactive') {
      console.warn('[Recorder] MediaRecorder already inactive — uploading collected chunks');
      const p = _uploadFullRecording();
      if (engine.recAudioCtx) { engine.recAudioCtx.close().catch(() => { }); engine.recAudioCtx = null; engine.recDestination = null; }
      return p;
    }

    return new Promise(resolve => {
      engine.mediaRecorder.onstop = async () => {
        await _uploadFullRecording();
        if (engine.recAudioCtx) { engine.recAudioCtx.close().catch(() => { }); engine.recAudioCtx = null; engine.recDestination = null; }
        resolve();
      };
      engine.mediaRecorder.stop();
    });
  }

  return {
    _buildRecordingStream, startRecording,
    _startBackgroundSaves, _stopBackgroundSaves,
    _emergencySaveAsync, _emergencySaveSync,
    stopAndUploadRecording,
  };
}