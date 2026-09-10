/**
 * sseStream.js — shared SSE (text/event-stream) reader used by all 4
 * sentence-by-sentence-TTS endpoints (userResponseStream, aiInterruptStream,
 * resumeAfterInterruptStream, nudgeCandidate). Ported from interview.js's
 * `_processSSEStream()` / `handleUserInput()` / `handleInterruptResponse()`.
 */
export function attachSseStream(engine) {
  async function handleUserInput(text) {
    await _processSSEStream('/api/userResponseStream', { session_id: engine.sessionId, text });
  }

  async function handleInterruptResponse(text) {
    await _processSSEStream('/api/resumeAfterInterruptStream', { session_id: engine.sessionId, text });
  }

  /**
   * Reads sentences from the server and immediately queues each one on the
   * avatar synthesizer so it starts speaking ~1-3s earlier than waiting for
   * the full response.
   */
  async function _processSSEStream(url, body) {
    engine.STATE = 'thinking'; engine.setStatus('Thinking…', '');
    engine.showMicPill('thinking');

    /* Reset streaming state */
    engine._speechQueue = [];
    engine._speechPending = 0;
    engine._streamComplete = false;
    engine._interviewEndedFlag = false;
    engine._isStreamingMode = true;

    try {
      const response = await engine.api.postStream(url, body);

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        console.error('[Stream] HTTP error:', response.status, errData);
        engine._isStreamingMode = false;
        engine.setStatus('Error — retrying…', 'error');
        setTimeout(() => engine.goListening(), 1500);
        return;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        /* Process complete SSE messages (delimited by \n\n) */
        while (true) {
          const idx = buffer.indexOf('\n\n');
          if (idx === -1) break;
          const message = buffer.slice(0, idx);
          buffer = buffer.slice(idx + 2);

          for (const line of message.split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try {
              const data = JSON.parse(line.slice(6));

              if (data.type === 'interrupt_phrase' && data.text) {
                /* Speak the interrupt/conciseness phrase as a FULLY ISOLATED
                   TTS utterance — increments _speechPending so the stream
                   waits for TurnEnd before playing the next question. */
                engine._speechQueue.push(data.text);
                engine._speechPending++;
                console.log('[Stream] InterruptPhrase:', data.text.slice(0, 80));
                engine.avatarSynth.speakTextAsync(
                  data.text,
                  () => { /* accepted */ },
                  err => {
                    console.error('[TTS InterruptPhrase]', err);
                    engine._speechPending = Math.max(0, engine._speechPending - 1);
                  }
                );
              } else if (data.type === 'sentence' && data.text) {
                engine._speechQueue.push(data.text);
                engine._speechPending++;
                console.log('[Stream] Sentence:', data.text.slice(0, 50));
                engine.avatarSynth.speakTextAsync(
                  data.text,
                  () => { /* TTS accepted — TurnStart/TurnEnd will handle state */ },
                  err => {
                    console.error('[TTS Stream]', err);
                    engine._speechPending = Math.max(0, engine._speechPending - 1);
                  }
                );
              } else if (data.type === 'tts_still_playing' || data.type === 'duplicate') {
                /* Server told us to ignore this input — do nothing, stay listening */
                console.log('[Stream] Ignored:', data.type);
              } else if (data.type === 'error') {
                console.error('[Stream] Server error:', data.message);
              } else if (data.type === 'done') {
                engine._interviewEndedFlag = data.interview_ended || false;
                engine._streamComplete = true;
                console.log('[Stream] Done. interview_ended:', engine._interviewEndedFlag,
                  'pending:', engine._speechPending);

                /* Edge case: no sentences (empty response or immediate end) */
                if (engine._speechPending <= 0) {
                  engine._isStreamingMode = false;
                  if (engine._interviewEndedFlag && !engine._finishCalled) {
                    engine.finishInterview();
                  } else {
                    engine.goListening(true);
                  }
                }
              }
            } catch (parseErr) {
              console.warn('[Stream] Parse error:', parseErr);
            }
          }
        }
      }
    } catch (e) {
      console.error('[SSEStream]', e);
      engine._isStreamingMode = false;
      engine.setStatus('Error — retrying…', 'error');
      setTimeout(() => engine.goListening(), 1500);
    }
  }

  return { handleUserInput, handleInterruptResponse, _processSSEStream };
}
