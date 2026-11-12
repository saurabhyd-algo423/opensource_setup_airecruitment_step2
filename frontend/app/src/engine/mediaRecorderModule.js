/**
 * mediaRecorderModule.js — composites candidate video + AI voice into one
 * recording, periodic background transcription saves, and the emergency-save
 * paths (tab hidden / hard close). Ported from interview.js's
 * `_buildRecordingStream()` / `startRecording()` / `_startBackgroundSaves()` /
 * `_emergencySaveSync()` / staged recording upload.
 * 
 * UPLOAD STRATEGY: Direct browser → Azure Blob Storage using SAS token.
 * Backend only generates SAS token; all block uploads bypass the backend.
 */
export function attachMediaRecorderModule(engine) {
  const RECORDING_BLOCK_BYTES = 4 * 1024 * 1024; // 4MB blocks (Azure max block size 100MB, 4MB is safe)
  const MAX_CONCURRENT_RECORDING_UPLOADS = 4;

  function _buildRecordingStream() {
    /*
     * VIDEO : candidate camera (mirrored, 1280x720 canvas @ 30 fps)
     * AUDIO : candidate mic  +  AI voice (TTS) — both mixed together
     *
     * HOW AI VOICE IS CAPTURED
     * The TTS player (TtsPlayer) runs its own AudioContext and feeds the AI
     * voice into a MediaStreamDestination exposed via engine.tts.getOutputStream().
     * We wrap that stream with recAudioCtx.createMediaStreamSource() and mix
     * it with the candidate mic into one MediaStreamDestination.
     */
    const canvas = engine.refs.recCanvas?.current;
    const ctx = canvas.getContext('2d');
    const camEl = engine.refs.camVideo?.current;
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

    /* 2. Audio mixing: candidate mic + AI voice (TTS) */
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

    /* B. AI voice — tap the TTS player's recording output stream.
       TtsPlayer keeps its own AudioContext (this.audioCtx) and feeds the AI
       voice into a MediaStreamDestination exposed via getOutputStream().
       That stream lives on a *different* AudioContext than recAudioCtx, so we
       wrap it with recAudioCtx.createMediaStreamSource() (the browser
       resamples if sample rates differ) and mix it into recDestination along
       with the mic. We deliberately do NOT connect anything to
       recAudioCtx.destination here: the recording mix must never play to the
       speakers — the TTS player already routes the same voice to speakers
       through its own graph, so connecting here would double it. */
    function _connectTtsVoice() {
      const ttsStream = engine.tts?.getOutputStream?.();
      if (!(ttsStream instanceof MediaStream)) return false;
      const audioTracks = ttsStream.getAudioTracks();
      if (audioTracks.length === 0) return false;
      try {
        const ttsSrc = engine.recAudioCtx.createMediaStreamSource(ttsStream);
        const ttsGain = engine.recAudioCtx.createGain();
        ttsGain.gain.value = 1.0;
        ttsSrc.connect(ttsGain);
        ttsGain.connect(engine.recDestination);
        console.log('[Recorder] AI voice connected (' + audioTracks.length + ' track/s)');
        return true;
      } catch (e) {
        console.warn('[Recorder] AI voice connect failed:', e.message);
        return false;
      }
    }

    /* Connect immediately if the TTS graph is already unlocked. The
       MediaStreamDestination track persists once created, so a single
       connection captures every sentence that plays after recording starts. */
    if (!_connectTtsVoice()) {
      console.warn('[Recorder] No TTS output stream yet — recording will be mic-only until the TTS player unlocks');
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
         audioBitsPerSecond:128000  → 128 kbps Opus — clear speech + AI voice
         videoBitsPerSecond:2000000 → 2 Mbps — reduces upload size for long interviews */
      const codecPrefs = [
        { mimeType: 'video/webm;codecs=vp9,opus', vbr: 2_000_000, abr: 128_000 },
        { mimeType: 'video/webm;codecs=vp8,opus', vbr: 2_000_000, abr: 128_000 },
        { mimeType: 'video/webm', vbr: 2_000_000, abr: 128_000 },
      ];
      const chosen = codecPrefs.find(p => MediaRecorder.isTypeSupported(p.mimeType))
        || { mimeType: '', vbr: 4_000_000, abr: 128_000 };

      engine.mediaRecorder = new MediaRecorder(stream, {
        ...(chosen.mimeType ? { mimeType: chosen.mimeType } : {}),
        videoBitsPerSecond: chosen.vbr,
        audioBitsPerSecond: chosen.abr,
      });
      /* Fix session timestamp once — used in the final recording blob name */
      const _n = new Date();
      engine._sessionTs =
        `${_n.getFullYear()}${String(_n.getMonth() + 1).padStart(2, '0')}${String(_n.getDate()).padStart(2, '0')}` +
        `_${String(_n.getHours()).padStart(2, '00')}${String(_n.getMinutes()).padStart(2, '00')}${String(_n.getSeconds()).padStart(2, '0')}`;

      engine._recordingUploadId = engine._sessionTs;
      engine._recordingPendingChunks = [];
      engine._recordingPendingBytes = 0;
      engine._recordingNextBlockIndex = 0;
      engine._recordingUploadedBlockCount = 0;
      engine._recordingUploadedBlockIndices = new Set();
      engine._recordingUploadQueue = [];
      engine._recordingUploadActiveCount = 0;
      engine._recordingUploadWaiters = [];
      engine._recordingUploadPromise = Promise.resolve();
      engine._recordingUploadError = null;
      engine._recordingContentType = 'video/webm';

      engine.mediaRecorder.ondataavailable = event => {
        if (!event.data.size || engine._recordingUploadError) return;
        engine._recordingPendingChunks.push(event.data);
        engine._recordingPendingBytes += event.data.size;
        if (engine._recordingPendingBytes >= RECORDING_BLOCK_BYTES) {
          _flushRecordingBlock();
        }
      };

      /* ── Chunk interval ──────────────────────────────────────────────
         100 ms chunks: small enough to avoid gap artefacts at seams,
         large enough not to overwhelm the ondataavailable handler.       */
engine.mediaRecorder.start(100);

      engine.setSnapshot({ recBadgeVisible: true });
      console.log('[Recorder] Started —', chosen.mimeType || 'browser default',
        `| video: ${chosen.vbr / 1000}kbps | audio: ${chosen.abr / 1000}kbps`);

      /* Get SAS token for direct upload */
      /* Fetch SAS token for direct browser→blob uploads. The promise is
         stored so queued block uploads can await it instead of polling. */
      engine._sasInfo = null;
      engine._sasTokenPromise = _fetchSasToken();

      /* Start periodic background saves now that recording is live */
      engine._startBackgroundSaves();
    } catch (err) {
      console.warn('[Recorder] Could not start:', err);
    }
  }

  async function _fetchSasToken() {
    try {
      const resp = await engine.api.getRecordingSasToken(engine.sessionId, engine._recordingUploadId);
      if (!resp.ok) throw new Error(resp.error || 'Failed to get SAS token');
      engine._sasInfo = resp;
      console.log('[Recorder] SAS token acquired, blob:', resp.blob_name);
      return resp;
    } catch (err) {
      console.error('[Recorder] Failed to get SAS token:', err);
      engine._recordingUploadError = err;
      throw err;
    }
  }

  /* ═══════════════════════════════════════════════════════════════════════════════
     BACKGROUND SAVES
     ═══════════════════════════════════════════════════════════════════════════════
     Every 30 s once recording starts: POST /api/saveTranscription
     (save_reason:"background"). Video is staged to Azure in blocks
     throughout the interview and committed on interview end or page exit.
     ═══════════════════════════════════════════════════════════════════════════════ */
  function _flushRecordingBlock() {
    if (!engine._recordingPendingChunks?.length) {
      return engine._recordingUploadPromise = _waitForRecordingUploads();
    }

    const parts = engine._recordingPendingChunks;
    engine._recordingPendingChunks = [];
    engine._recordingPendingBytes = 0;
    const combined = new Blob(parts, { type: engine._recordingContentType || 'video/webm' });
    for (let offset = 0; offset < combined.size; offset += RECORDING_BLOCK_BYTES) {
      const blockIndex = engine._recordingNextBlockIndex++;
      const block = combined.slice(offset, offset + RECORDING_BLOCK_BYTES, engine._recordingContentType || 'video/webm');
      engine._recordingUploadQueue.push({
        block,
        blockIndex,
        blockSize: Math.min(RECORDING_BLOCK_BYTES, combined.size - offset),
      });
    }

    _pumpRecordingUploads();
    engine._recordingUploadPromise = _waitForRecordingUploads();
    return engine._recordingUploadPromise;
  }

  function _waitForRecordingUploads() {
    if (!engine._recordingUploadActiveCount && !engine._recordingUploadQueue.length) {
      return Promise.resolve();
    }
    return new Promise(resolve => engine._recordingUploadWaiters.push(resolve));
  }

  function _settleRecordingUploadWaiters() {
    if (engine._recordingUploadActiveCount || engine._recordingUploadQueue.length) return;
    for (const resolve of engine._recordingUploadWaiters.splice(0)) resolve();
  }

  function _pumpRecordingUploads() {
    while (
      engine._recordingUploadActiveCount < MAX_CONCURRENT_RECORDING_UPLOADS
      && engine._recordingUploadQueue.length
    ) {
      const item = engine._recordingUploadQueue.shift();
      engine._recordingUploadActiveCount++;
      _uploadRecordingBlock(item).catch(error => {
        /* A permanently failed block is recorded but does NOT abort the rest
           of the queue — later blocks keep uploading, and the commit uses the
           contiguous uploaded count, so earlier video is preserved even if
           one block in the middle fails. */
        engine._recordingUploadError = error;
        console.error(`[Recorder] Block ${item.blockIndex} upload failed (continuing with remaining blocks):`, error);
      }).finally(() => {
        engine._recordingUploadActiveCount--;
        _pumpRecordingUploads();
        _settleRecordingUploadWaiters();
      });
    }
    _settleRecordingUploadWaiters();
  }

  async function _uploadRecordingBlock({ block, blockIndex, blockSize }) {
    // Await the SAS token fetch (never races: the promise resolves or the
    // fetch failure already set _recordingUploadError, which the pump honours).
    if (!engine._sasInfo) {
      if (engine._sasTokenPromise) {
        await engine._sasTokenPromise;
      }
      if (!engine._sasInfo) {
        throw new Error('SAS token not available');
      }
    }

    const { sas_token, blob_url } = engine._sasInfo;
    // Block ID must match backend commit format: base64 of 8-digit zero-padded index
    const blockId = btoa(String(blockIndex).padStart(8, '0'));
    // Put Block REST call: blob_url?comp=block&blockid=<base64_block_id>&<sas_token>
    const putBlockUrl = `${blob_url}?comp=block&blockid=${encodeURIComponent(blockId)}&${sas_token}`;

    let lastError;
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        const response = await fetch(putBlockUrl, {
          method: 'PUT',
          headers: {
            'Content-Type': engine._recordingContentType || 'video/webm',
            'Content-Length': String(block.size),
            'x-ms-version': '2023-11-03',
          },
          body: block,
        });

        if (!response.ok) {
          const errText = await response.text().catch(() => '');
          throw new Error(`HTTP ${response.status}: ${errText}`);
        }

        engine._recordingUploadedBlockIndices.add(blockIndex);
        while (engine._recordingUploadedBlockIndices.has(engine._recordingUploadedBlockCount)) {
          engine._recordingUploadedBlockCount++;
        }
        console.log(`[Recorder] Staged block ${blockIndex + 1} (${(blockSize / 1024).toFixed(0)} KB) → direct`);
        return;
      } catch (error) {
        lastError = error;
        if (attempt < 3) await new Promise(resolve => setTimeout(resolve, attempt * 500));
      }
    }

    engine._recordingUploadError = lastError;
    console.error(`[Recorder] Block ${blockIndex} upload failed:`, lastError);
  }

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
     Page exit sends a final checkpoint and best-effort recording upload.
     ════════════════════════════════════════════════════════════════════ */
  function _emergencySaveSync() {
    if (!engine.sessionId || engine.STATE === 'idle' || engine._finishCalled) return;
    console.log('[Emergency] Hard close — sync beacon save');

    engine.api.disconnectBeacon(engine.sessionId, engine._getConnectionId());
    console.log('[Emergency] Disconnect beacon sent');

    engine.api.saveTranscriptionBeacon(engine.sessionId, 'emergency');
    console.log('[Emergency] Transcription beacon sent');

    if (engine._recordingUploadedBlockCount && engine._recordingUploadId) {
      const sent = engine.api.completeRecordingBeacon({
        session_id: engine.sessionId,
        recording_id: engine._recordingUploadId,
        block_count: engine._recordingUploadedBlockCount,
        content_type: engine._recordingContentType || 'video/webm',
      });
      if (!sent) console.warn('[Emergency] Recording commit beacon was not accepted');
      else console.log('[Emergency] Recording commit beacon sent');
    }
  }

  /* A tab switch does not stop or finalize the interview recording. */
  let emergencySaveSent = false;
  /* Register on page exit; both events can fire for one navigation. */
  function onPageExit() {
    if (emergencySaveSent) return;
    emergencySaveSent = true;
    _emergencySaveSync();
  }
  window.addEventListener('beforeunload', onPageExit);
  window.addEventListener('pagehide', onPageExit);

  /* ════════════════════════════════════════════════════════════════════
     STOP, FLUSH AND COMMIT RECORDING
     ════════════════════════════════════════════════════════════════════ */
  async function stopAndFlushRecording() {
    _stopBackgroundSaves();
    if (engine.canvasDrawLoop) { cancelAnimationFrame(engine.canvasDrawLoop); engine.canvasDrawLoop = null; }
    engine.setSnapshot({ recBadgeVisible: false });

    if (engine.mediaRecorder?.state === 'recording') {
      await new Promise(resolve => {
        engine.mediaRecorder.addEventListener('stop', resolve, { once: true });
        engine.mediaRecorder.addEventListener('error', event => {
          console.warn('[Recorder] MediaRecorder error while stopping; waiting for final data:', event.error);
        }, { once: true });
        engine.mediaRecorder.stop();
      });
    }

    await _flushRecordingBlock();
    await engine._recordingUploadPromise;
    if (engine._recordingUploadError) throw engine._recordingUploadError;
    if (engine.recAudioCtx) {
      await engine.recAudioCtx.close().catch(() => {});
      engine.recAudioCtx = null;
      engine.recDestination = null;
    }
    return engine._recordingUploadedBlockCount;
  }

  async function completeRecordingUpload() {
    if (!engine.sessionId) throw new Error('Cannot commit recording without an interview session');

    // Settle any blocks still queued or in flight before asking the backend
    // to commit — otherwise the commit may reference a block that never made
    // it to Azure (InvalidBlobOrBlock).
    await _flushRecordingBlock();
    await engine._recordingUploadPromise;

    const uploadedCount = engine._recordingUploadedBlockCount || 0;
    if (!uploadedCount) throw new Error('No recording blocks were uploaded');

    let lastError;
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        const response = await engine.api.completeRecording({
          session_id: engine.sessionId,
          recording_id: engine._recordingUploadId,
          block_count: uploadedCount,
          content_type: engine._recordingContentType || 'video/webm',
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
        console.log(`[Recorder] Recording uploaded ✓ (${uploadedCount} blocks) → ${data.blob?.blob_url}`);
        return data.blob;
      } catch (error) {
        lastError = error;
        if (attempt < 3) await new Promise(resolve => setTimeout(resolve, attempt * 1000));
      }
    }

    throw lastError;
  }

  return {
    _buildRecordingStream, startRecording,
    _startBackgroundSaves, _stopBackgroundSaves,
    _emergencySaveSync,
    stopAndFlushRecording, completeRecordingUpload,
  };
}