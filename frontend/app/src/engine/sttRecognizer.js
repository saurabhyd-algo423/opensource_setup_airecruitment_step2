import { FILLER_REGEX, STT_VAD_RECENCY_MS, TOKEN_REFRESH_MS } from './constants.js';
import { io } from 'socket.io-client';

export function hasRecentVadSpeech(engine, now = Date.now()) {
  if (!engine._vadConnected) return true;
  const elapsedMs = now - engine._lastVadSpeechMs;
  return engine._lastVadSpeechMs > 0 && elapsedMs >= 0 && elapsedMs <= STT_VAD_RECENCY_MS;
}

/**
 * sttRecognizer.js — Inworld STT streaming and Azure recognizer lifecycle.
 */
export function attachSttRecognizer(engine) {
  function handlePartial(text) {
    text = (text || '').trim();
    if (!text) return;
    if (engine.STATE === 'speaking') { engine.doInterrupt(); return; }
    if (engine.STATE !== 'listening') return;
    engine.showMicPill('listening', [engine._candidateTurnFinal, text].filter(Boolean).join(' '));
    engine._lastSttSpeechMs = Date.now();
    engine._postSpeechDone = false;
    engine._lastEnergyMs = Date.now();
    engine._hadEnergyThisTurn = true;
    engine._cancelTurnGrace('candidate resumed speaking (STT interim)');
    engine._candidateTurnPartial = text;
    console.log(`[DIAG-STT] Added to turn buffer (partial): len=${text.length}`);
    if (FILLER_REGEX.test(text)) {
      engine._fillerHoldMs = Date.now();
      console.log('[Prosody] filler word detected — extending hold:', text.slice(-20));
    }
    engine._checkAndTriggerAIInterrupt();
    engine._scheduleTurnGrace();
  }

  function handleFinal(text) {
    text = (text || '').trim();
    if (!text) return;
    if (engine.STATE !== 'listening') { console.log('[STT] Ignored (STATE=' + engine.STATE + '):', text); return; }
    if (engine.submitLock || text === engine.lastSubmittedText) { console.log('[STT] Dedup skip:', text); return; }
    console.log('[STT] Phrase finalized — starting breath-pause grace window:', text);
    engine._lastSttSpeechMs = Date.now();
    engine._postSpeechDone = false;
    engine._candidateTurnFinal += (engine._candidateTurnFinal ? ' ' : '') + text;
    engine._candidateTurnPartial = '';
    engine.showMicPill('listening', engine._candidateTurnFinal);
    engine._accumulatedSpeech += (engine._accumulatedSpeech ? ' ' : '') + text;
    console.log(`[DIAG-STT] Added to turn buffer (final): added_len=${text.length}, turn_buf_len=${engine._candidateTurnFinal.length}`);
    engine._scheduleTurnGrace();
  }

  function setupInworldRecognizer() {
    if (engine.sttSocket) engine.sttSocket.disconnect();
    engine.sttSocket = io('/stt', {
      transports: ['websocket'],
      auth: { session_id: engine.sessionId },
    });
    engine.sttSocket.on('connect', () => {
      console.log('[DIAG-STT] /stt socket connected');
      console.log('[Inworld STT] Streaming connection ready');
    });
    engine.sttSocket.on('stt_ready', () => console.log('[Inworld STT] Upstream stream ready'));
    engine.sttSocket.on('transcript', ({ text, is_final }) => {
      console.log(`[DIAG-STT] Transcript received: len=${(text || '').length}, type=${is_final ? 'final' : 'partial'}`);
      if ((text || '').trim() && !hasRecentVadSpeech(engine)) {
        const diagMsSinceVad = engine._lastVadSpeechMs > 0 ? Date.now() - engine._lastVadSpeechMs : null;
        console.log(`[DIAG-STT] VAD gate: DROPPED, ms_since_vad=${diagMsSinceVad}, vad_connected=${Boolean(engine._vadConnected)}`);
        console.warn('[Inworld STT] Ignored transcript without recent microphone speech');
        return;
      }
      if ((text || '').trim()) {
        const diagMsSinceVad = engine._lastVadSpeechMs > 0 ? Date.now() - engine._lastVadSpeechMs : null;
        console.log(`[DIAG-STT] VAD gate: ACCEPTED, ms_since_vad=${diagMsSinceVad}, vad_connected=${Boolean(engine._vadConnected)}`);
      }
      console.log(`[Inworld STT] ${is_final ? 'Final' : 'Interim'}:`, text);
      if (is_final) handleFinal(text);
      else handlePartial(text);
    });
    engine.sttSocket.on('stt_error', ({ message }) => {
      console.error('[Inworld STT] Error:', message);
      engine.setStatus('Speech recognition connection error', 'error');
    });
    engine.sttSocket.on('connect_error', (error) => {
      console.error('[Inworld STT] Connection failed:', error);
      engine.setStatus('Speech recognition connection error', 'error');
    });
    engine.sttSocket.on('disconnect', (reason) => {
      console.log(`[DIAG-STT] /stt socket disconnected: reason=${reason}`);
      console.warn('[Inworld STT] Streaming connection closed');
    });
  }

  function setupRecognizer() {
    if (engine.cfg.sttProvider === 'inworld') {
      setupInworldRecognizer();
      return;
    }
    const SpeechSDK = window.SpeechSDK;
    const audioCfg = SpeechSDK.AudioConfig.fromStreamInput(engine.pushStream);
    engine.recognizer = new SpeechSDK.SpeechRecognizer(engine.speechCfg, audioCfg);

    engine.recognizer.recognizing = (_s, e) => {
      const text = e.result.text.trim();
      if (!text) return;
      if (engine.STATE === 'speaking') { engine.doInterrupt(); return; }
      if (engine.STATE === 'listening') {
        engine.showMicPill(
          'listening',
          [engine._candidateTurnFinal, text].filter(Boolean).join(' ')
        );
        engine._lastSttSpeechMs = Date.now();
        engine._postSpeechDone = false;
        /* Fallback signal: if STT hears interim speech, the candidate is
           clearly talking — keep silence-watch timers alive even if the
           Silero VAD socket is down/unavailable. */
        engine._lastEnergyMs = Date.now();
        engine._hadEnergyThisTurn = true;
        /* Candidate is talking again — if a breath-pause grace timer was
           pending from a just-finalized phrase, cancel it so we don't
           commit the turn out from under them. */
        engine._cancelTurnGrace('candidate resumed speaking (STT interim)');
        /* Accumulate partial text for AI interrupt analysis */
        engine._candidateTurnPartial = text;
        /* ── Approach 4: filler-word cue — "umm", "uh", "so", "like…" trailing
           the live partial transcript is a strong "not finished yet" signal,
           same role as a rising pitch contour. Refreshes the same hold. ── */
        if (FILLER_REGEX.test(text)) {
          engine._fillerHoldMs = Date.now();
          console.log('[Prosody] filler word detected — extending hold:', text.slice(-20));
        }
        engine._checkAndTriggerAIInterrupt();
      }
    };

    engine.recognizer.recognized = async (_s, e) => {
      if (e.result.reason !== window.SpeechSDK.ResultReason.RecognizedSpeech) return;
      const text = e.result.text.trim();
      if (!text) return;
      if (engine.STATE !== 'listening') { console.log('[STT] Ignored (STATE=' + engine.STATE + '):', text); return; }
      if (engine.submitLock || text === engine.lastSubmittedText) { console.log('[STT] Dedup skip:', text); return; }
      console.log('[STT] Phrase finalized — starting breath-pause grace window:', text);
      engine._lastSttSpeechMs = Date.now();
      engine._postSpeechDone = false;

      /* Accumulate finalized phrase into the turn buffer & clear partial */
      engine._candidateTurnFinal += (engine._candidateTurnFinal ? ' ' : '') + text;
      engine._candidateTurnPartial = '';
      engine.showMicPill('listening', engine._candidateTurnFinal);
      /* _accumulatedSpeech survives goListening() VAD-reject calls */
      engine._accumulatedSpeech += (engine._accumulatedSpeech ? ' ' : '') + text;

      /* Don't commit yet — Azure just finalized a PHRASE, not necessarily the
         whole TURN. Give the candidate _TURN_END_GRACE_MS to resume before
         treating this as the end of their answer. STATE stays 'listening'
         throughout, so real mic audio keeps flowing to STT/VAD the whole
         time (nothing is silenced or missed). */
      engine._scheduleTurnGrace();
    };

    engine.recognizer.canceled = (_s, e) => {
      console.warn('[STT] Canceled:', e.reason, e.errorDetails);
      engine._sttCancelCount++;

      /* StatusCode 1006 = auth failure (expired token) or network drop.
         Always rebuild the recognizer with a fresh token rather than
         restarting on the same dead speechCfg — which causes the infinite
         cancel → restart → cancel loop visible in the console.            */
      const delayMs = Math.min(1000 * engine._sttCancelCount, 5000); // back-off up to 5 s
      setTimeout(async () => {
        if (engine.STATE === 'done' || engine._finishCalled) return;
        try {
          await engine._rebuildRecognizer();
          engine._sttCancelCount = 0;
          console.log('[STT] Rebuilt and restarted after cancel');
        } catch (err) {
          console.error('[STT] Rebuild failed:', err);
          /* Last resort: try a plain restart on whatever token we have */
          if (engine.STATE === 'listening' || engine.STATE === 'speaking') {
            engine.recognizer.startContinuousRecognitionAsync(
              () => console.log('[STT] Plain restart after rebuild failure'),
              err2 => console.error('[STT] Plain restart also failed:', err2)
            );
          }
        }
      }, delayMs);
    };
  }

  function startSTT() {
    if (engine.cfg.sttProvider === 'inworld') return;
    engine.recognizer.startContinuousRecognitionAsync(
      () => console.log('[STT] Running'),
      err => console.error('[STT] Start failed:', err)
    );
  }

  /**
   * Fetch a FORCED-FRESH token (bypassing the backend 9-min cache), update
   * speechCfg, tear down the old recognizer, build a new one, and restart STT.
   * Called from the canceled handler on StatusCode 1006 (auth failure).
   */
  async function _rebuildRecognizer() {
    if (engine.cfg.sttProvider === 'inworld') return;
    console.log('[TokenRefresh] Rebuilding recognizer with force-fresh token…');

    try {
      await new Promise((res, rej) => {
        engine.recognizer.stopContinuousRecognitionAsync(res, rej);
      });
    } catch (_) { /* already stopped / dead — fine */ }
    try { engine.recognizer.close(); } catch (_) { }

    const tok = await engine.api.getSpeechToken(true);
    if (tok.error) throw new Error('[TokenRefresh] getSpeechToken error: ' + tok.error);
    console.log('[TokenRefresh] Force-fresh token fetched, expiresAt:', new Date(tok.expiresAt).toISOString());

    engine.speechCfg.authorizationToken = tok.token;

    setupRecognizer();

    if (engine.STATE !== 'done' && !engine._finishCalled) {
      startSTT();
      console.log('[TokenRefresh] STT restarted with force-fresh token');
    }
  }

  /**
   * Start the proactive 9-minute token refresh cycle. Runs for the full
   * 30-minute interview, stopped only when the interview truly ends.
   */
  function _startTokenRefresh() {
    if (engine.cfg.sttProvider !== 'azure' && engine.cfg.ttsProvider !== 'azure') return;
    if (engine._tokenRefreshTimer) return;   // already running
    engine._tokenRefreshTimer = setInterval(async () => {
      if (engine.STATE === 'done' || engine._finishCalled) {
        engine._stopTokenRefresh();
        return;
      }
      console.log('[TokenRefresh] Proactive refresh — fetching new token…');
      try {
        const tok = await engine.api.getSpeechToken();
        if (tok.error) throw new Error(tok.error);
        engine.speechCfg.authorizationToken = tok.token;
        console.log('[TokenRefresh] Token hot-swapped, expiresAt:', new Date(tok.expiresAt).toISOString());
        engine._sttCancelCount = 0;   // reset cancel counter after a successful refresh
      } catch (err) {
        console.error('[TokenRefresh] Proactive refresh failed, forcing rebuild:', err);
        try { await engine._rebuildRecognizer(); } catch (e2) { console.error('[TokenRefresh] Rebuild also failed:', e2); }
      }
    }, TOKEN_REFRESH_MS);
    console.log('[TokenRefresh] Proactive refresh scheduled every', TOKEN_REFRESH_MS / 60000, 'min — runs for full 30-min interview');
  }

  function _stopTokenRefresh() {
    if (engine._tokenRefreshTimer) {
      clearInterval(engine._tokenRefreshTimer);
      engine._tokenRefreshTimer = null;
      console.log('[TokenRefresh] Refresh timer cleared');
    }
  }

  function stopSTT() {
    if (engine.sttSocket) {
      engine.sttSocket.disconnect();
      engine.sttSocket = null;
    }
  }

  return { setupRecognizer, startSTT, stopSTT, _rebuildRecognizer, _startTokenRefresh, _stopTokenRefresh };
}
