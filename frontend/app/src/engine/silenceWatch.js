import {
  AI_INTERRUPT_FIRST, AI_INTERRUPT_STRIDE, PROSODY_HOLD_WINDOW_MS,
  TURN_END_GRACE_MS, AI_INTERRUPT_EARLY_MS, POST_SPEECH_MS,
  SILENCE_TIER1_MS, SILENCE_TIER2_MS, SW_POLL_MS, ENERGY_LATCH_MS,
} from './constants.js';

/**
 * silenceWatch.js — the adaptive turn-taking system: breath-pause grace
 * window, 2-tier silence nudges, AI-content-based interruption, and the
 * candidate-interrupts-avatar path. Ported from interview.js's
 * `goListening()` / `_checkAndTriggerAIInterrupt()` / `doAIInterrupt()` /
 * `_startSilenceWatch()` / `_silenceWatchLoop()` / `_scheduleTurnGrace()` /
 * `_commitTurn()` / `_doPostSpeechPause()` / `_doTier1Nudge()` /
 * `_doTier2MoveOn()` / `_fireNudge()` / `doInterrupt()`.
 */
export function attachSilenceWatch(engine) {
  function goListening(newTurn = false) {
    engine.STATE = 'listening'; engine.submitLock = false;
    engine.showMicPill('listening');
    engine.setStatus('Listening — speak now', 'active');
    engine._cancelTurnGrace('goListening');

    if (newTurn) {
      /* Full turn reset — new AI question was just asked */
      engine._candidateTurnFinal = '';
      engine._candidateTurnPartial = '';
      engine._aiInterruptWordCount = 0;
      engine._aiInterruptTriggered = false;
      engine._accumulatedSpeech = '';
      engine._hadEnergyThisTurn = false;
      engine._lastSttSpeechMs = 0;
      engine._silenceCumulMs = 0;
      engine._silenceTier = 0;
      engine._postSpeechDone = false;
      engine._nudgeInFlight = false;
      engine._lastEnergyMs = Date.now(); /* grace period — don't immediately fire timers */
    }
    engine._aiInterruptInFlight = false;
    engine._startSilenceWatch();
  }

  /* ════════════════════════════════════════════════════════════════════
     AI INTERRUPT — Content-quality based interruption of candidate
     ════════════════════════════════════════════════════════════════════ */
  function _checkAndTriggerAIInterrupt() {
    if (engine._aiInterruptTriggered || engine._aiInterruptInFlight) return;
    if (engine.STATE !== 'listening') return;

    const combined = (engine._candidateTurnFinal + ' ' + engine._candidateTurnPartial).trim();
    const totalWords = combined.split(/\s+/).filter(Boolean).length;

    if (totalWords < AI_INTERRUPT_FIRST) return;

    const nextMilestone = engine._aiInterruptWordCount === 0
      ? AI_INTERRUPT_FIRST
      : engine._aiInterruptWordCount + AI_INTERRUPT_STRIDE;
    if (totalWords < nextMilestone) return;

    engine._aiInterruptWordCount = totalWords;
    engine._aiInterruptInFlight = true;

    const snapshot = combined;   // capture stable snapshot for the async call
    console.log(`[AIInterrupt] Analysing at ${totalWords} words…`);

    engine.api.analyzeCandidate(engine.sessionId, snapshot)
      .then(result => {
        engine._aiInterruptInFlight = false;
        if (!result.should_interrupt) {
          console.log(`[AIInterrupt] CONTINUE — ${result.reason}`);
          return;
        }
        if (engine.STATE !== 'listening' || engine._aiInterruptTriggered || engine.submitLock) return;

        console.log(`[AIInterrupt] INTERRUPT — ${result.reason}`);
        engine._aiInterruptTriggered = true;
        doAIInterrupt(snapshot, result.interrupt_phrase || 'Thank you — let me ask you the next question.');
      })
      .catch(err => {
        engine._aiInterruptInFlight = false;
        console.warn('[AIInterrupt] Analysis error:', err);
      });
  }

  async function doAIInterrupt(partialText, interruptPhrase) {
    if (engine.STATE === 'done') return;

    console.log('[AIInterrupt] Firing — phrase:', interruptPhrase);

    engine.submitLock = true;
    engine.STATE = 'thinking';
    engine._stopSilenceWatch();
    engine.showMicPill('thinking');
    engine.setStatus('AI thinking…', '');

    await engine._processSSEStream('/api/aiInterruptStream', {
      session_id: engine.sessionId,
      partial_text: partialText,
      interrupt_phrase: interruptPhrase,
    });

    engine.submitLock = false;
    engine._aiInterruptTriggered = false;
  }

  /* ════════════════════════════════════════════════════════════════════
     SILENCE WATCH — adaptive conversation system
     ════════════════════════════════════════════════════════════════════ */
  function _startSilenceWatch() {
    engine._stopSilenceWatch();
    if (!engine.sessionId || engine.STATE !== 'listening') return;
    engine._lastEnergyMs = engine._lastEnergyMs || Date.now();
    engine._silenceWatchIv = setInterval(_silenceWatchLoop, SW_POLL_MS);
  }

  function _stopSilenceWatch() {
    if (engine._silenceWatchIv) { clearInterval(engine._silenceWatchIv); engine._silenceWatchIv = null; }
  }

  /* Approach 4: true while a recent rising-pitch or filler-word cue is still
     "fresh". Used only to delay confirming silence — never to force speech
     or trigger submission on its own. */
  function _prosodyHoldActive() {
    const now = Date.now();
    return (now - engine._prosodyHoldMs) < PROSODY_HOLD_WINDOW_MS ||
      (now - engine._fillerHoldMs) < PROSODY_HOLD_WINDOW_MS;
  }

  /**
   * (Re)start the breath-pause grace timer. Called every time Azure
   * finalizes a phrase. If the candidate stays silent for the full window,
   * _commitTurn() submits (or rejects) exactly like an immediate-commit would.
   */
  function _scheduleTurnGrace() {
    if (engine._turnGraceTimer) clearTimeout(engine._turnGraceTimer);
    engine._turnGraceStartMs = Date.now();
    engine._turnGraceTimer = setTimeout(_commitTurn, TURN_END_GRACE_MS);
  }

  function _cancelTurnGrace(reason) {
    if (engine._turnGraceTimer) {
      clearTimeout(engine._turnGraceTimer);
      engine._turnGraceTimer = null;
      console.log(`[TurnGrace] Cancelled — ${reason}`);
    }
  }

  async function _commitTurn() {
    engine._turnGraceTimer = null;
    if (engine.STATE !== 'listening' || engine.submitLock) return;
    const text = engine._accumulatedSpeech.trim();
    if (!text) return;

    engine.submitLock = true; engine.STATE = 'thinking'; engine.showMicPill('thinking');
    engine._stopSilenceWatch();

    try {
      const vad = await engine.api.semanticVad(text, true);
      if (!vad.is_speech || !vad.is_complete) {
        console.log('[VAD] Rejected (' + vad.reason + '):', text);
        engine.submitLock = false; engine.goListening(); return;
      }
    } catch (_) { console.warn('[VAD] Unreachable — submitting anyway'); }

    engine.lastSubmittedText = text;
    const isAfterInterrupt = engine.wasInterrupt;
    engine.wasInterrupt = false; engine.submitLock = false;

    if (isAfterInterrupt) {
      await engine.handleInterruptResponse(text);
    } else {
      await engine.handleUserInput(text);
    }
  }

  function _silenceWatchLoop() {
    /* Guard: only run while genuinely listening and session is live */
    if (engine.STATE !== 'listening' || !engine.sessionId || engine._finishCalled) {
      engine._stopSilenceWatch(); return;
    }
    /* Don't fire while a nudge or AI interrupt is already being processed */
    if (engine._nudgeInFlight || engine._aiInterruptTriggered || engine.submitLock) return;

    const now = Date.now();
    const msSinceEnergy = now - engine._lastEnergyMs;
    /* Approach 4: a fresh prosody/filler cue blocks silence confirmation the
       same way ongoing energy does. */
    const silenceConfirmed = msSinceEnergy >= ENERGY_LATCH_MS && !_prosodyHoldActive();

    /* Azure's live transcript is an independent speech signal. Do not let a
       noisy or stuck-positive Silero VAD stream keep a recognized answer in
       the listening state indefinitely. */
    const hasTranscript = !!(
      (engine._accumulatedSpeech || '').trim() ||
      (engine._candidateTurnPartial || '').trim()
    );
    const sttSilenceMs = engine._lastSttSpeechMs
      ? now - engine._lastSttSpeechMs
      : 0;
    if (
      hasTranscript &&
      engine._hadEnergyThisTurn &&
      !engine._postSpeechDone &&
      sttSilenceMs >= POST_SPEECH_MS
    ) {
      engine._postSpeechDone = true;
      _doPostSpeechPause();
      return;
    }

    if (!silenceConfirmed) {
      /* Candidate is making sound (or just gave a prosody/filler cue) — reset
         cumulative silence counter fully. Without a full reset here, multiple
         short pauses (1-2s each) add up cumulatively and trigger Tier 1 even
         while the candidate is actively mid-answer. */
      engine._silenceCumulMs = 0;
      engine._silenceTier = 0;
      if (msSinceEnergy < ENERGY_LATCH_MS) engine._postSpeechDone = false;
      return;
    }

    /* True silence — accumulate */
    engine._silenceCumulMs += SW_POLL_MS;

    /* ── Post-speech pause: candidate spoke then stopped ─────────────── */
    if (engine._hadEnergyThisTurn && !engine._postSpeechDone && engine._silenceCumulMs >= POST_SPEECH_MS) {
      engine._postSpeechDone = true;
      _doPostSpeechPause();
      return;
    }

    /* ── Tier 1: silence for SILENCE_TIER1_MS ─────────────────────────
       Fires whether or not the candidate spoke — covers both "never spoke"
       and "spoke too briefly / post-speech nudge didn't advance" cases.   */
    if (engine._silenceTier < 1 && engine._silenceCumulMs >= SILENCE_TIER1_MS) {
      engine._silenceTier = 1;
      engine._silenceCumulMs = 0;   /* reset for tier 2 measurement */
      _doTier1Nudge();
      return;
    }

    /* ── Tier 2: still silent after tier 1 nudge ─────────────────────── */
    if (engine._silenceTier >= 1 && engine._silenceTier < 2 && engine._silenceCumulMs >= (SILENCE_TIER2_MS - SILENCE_TIER1_MS)) {
      engine._silenceTier = 2;
      _doTier2MoveOn();
    }
  }

  /**
   * Post-speech pause: candidate spoke some words then went quiet.
   * Enough words → submit directly. Too short → treat as silence, nudge.
   */
  async function _doPostSpeechPause() {
    const finalizedText = engine._accumulatedSpeech.trim();
    const partialText = (engine._candidateTurnPartial || '').trim();
    const text = finalizedText || partialText;
    const words = text ? text.split(/\s+/).length : 0;
    console.log(`[SilenceWatch] Post-speech pause — ${words} word(s) accumulated`);

    if (words >= 15) {
      /* Enough words for a real answer — submit directly.
         6-word answers are almost always sentence fragments, not complete
         interview responses, so the threshold is raised to 15. */
      console.log('[SilenceWatch] Submitting accumulated speech:', text.slice(0, 60));
      if (!finalizedText) {
        engine._accumulatedSpeech = text;
        engine._candidateTurnPartial = '';
        engine._stopSilenceWatch();
        engine.submitLock = true;
        engine.STATE = 'thinking';
        engine.showMicPill('thinking');
        await engine.handleUserInput(text);
        return;
      }
      engine._stopSilenceWatch();
      engine.submitLock = true; engine.STATE = 'thinking'; engine.showMicPill('thinking');
      await engine.handleUserInput(text);
    } else {
      /* Too short — probably a false start; give a gentle post-silence nudge */
      console.log('[SilenceWatch] Accumulated text too short — post_silence nudge');
      await _fireNudge('post_silence', text);
    }
  }

  async function _doTier1Nudge() {
    console.log('[SilenceWatch] Tier 1 — rephrase nudge');
    await _fireNudge('rephrase', '');
  }

  async function _doTier2MoveOn() {
    console.log('[SilenceWatch] Tier 2 — move on');
    await _fireNudge('move_on', engine._accumulatedSpeech.trim());
  }

  /**
   * Core nudge dispatcher — calls /api/nudgeCandidate via the shared
   * SSE stream processor so the avatar speaks naturally.
   */
  async function _fireNudge(nudgeType, candidateText) {
    if (engine._nudgeInFlight || engine.STATE === 'done' || engine._finishCalled) return;
    if (engine.submitLock) return;

    /* ── Critical: wait briefly and re-check before committing ──
       If the silence timer fires at T=4s but the candidate already started
       speaking at T=3.8s, we would interrupt them mid-answer. This 600ms
       re-check window catches that race condition. */
    await new Promise(r => setTimeout(r, 600));
    if (engine._hadEnergyThisTurn && (Date.now() - engine._lastEnergyMs) < ENERGY_LATCH_MS) {
      console.log('[Nudge] Aborted — candidate started speaking before nudge fired');
      return;
    }
    if (_prosodyHoldActive()) {
      console.log('[Nudge] Aborted — prosody/filler cue suggests candidate still mid-thought');
      return;
    }
    if (engine.submitLock || engine.STATE === 'done' || engine._finishCalled) return;

    engine._nudgeInFlight = true;
    engine._stopSilenceWatch();
    engine.submitLock = true; engine.STATE = 'thinking'; engine.showMicPill('thinking');
    engine.setStatus('AI thinking…', '');

    console.log(`[Nudge] Firing type=${nudgeType} text="${(candidateText || '').slice(0, 40)}"`);

    await engine._processSSEStream('/api/nudgeCandidate', {
      session_id: engine.sessionId,
      nudge_type: nudgeType,
      candidate_text: candidateText || '',
    });

    engine._nudgeInFlight = false;
    engine.submitLock = false;
    /* goListening(true) is called by TurnEnd after the SSE stream completes */
  }

  /* ════════════════════════════════════════════════════════════════════
     INTERRUPT — candidate speaks while avatar is 'speaking'
     ════════════════════════════════════════════════════════════════════ */
  function doInterrupt() {
    if (engine.STATE !== 'speaking') return;

    /* ── Classify the interrupt for logging ──
       Both directions land here, so we distinguish them by how far into the
       AI's turn the cut-off happened:
         • very early → the AI had barely started, most likely it spoke over
           a candidate who hadn't actually finished ("ai_interrupted_candidate").
         • later, with real content already spoken → the candidate chose to
           cut the AI off mid-question ("candidate_interrupted_ai").
       This is a heuristic, not a certainty. */
    const msIntoAiTurn = Date.now() - engine._aiSpeechStartMs;
    const eventType = (msIntoAiTurn < AI_INTERRUPT_EARLY_MS || engine.currentWordIdx < 4)
      ? 'ai_interrupted_candidate'
      : 'candidate_interrupted_ai';

    engine.STATE = 'listening'; engine.wasInterrupt = true;
    engine.stopWordTicker();
    engine._stopSilenceWatch();
    if (engine.tts) engine.tts.cancel();
    engine._speechQueue = [];
    engine._speechPending = 0;
    console.log(`[Interrupt] ${eventType} — stopped at word ~${engine.currentWordIdx}, ${msIntoAiTurn}ms into AI turn`);

    engine.setSnapshot({ subtitleText: '' });
    engine.showMicPill('listening');
    engine.setStatus('Listening…', 'active');
    engine.api.notifyInterrupt({
      session_id: engine.sessionId,
      word_index: engine.currentWordIdx,
      event_type: eventType,          // 'candidate_interrupted_ai' | 'ai_interrupted_candidate'
      ms_into_ai_turn: msIntoAiTurn,   // how far the avatar had gotten before being cut off
      timestamp: new Date().toISOString(),
    });
    engine.currentWordIdx = 0;
  }

  return {
    goListening, _checkAndTriggerAIInterrupt, doAIInterrupt,
    _startSilenceWatch, _stopSilenceWatch, _prosodyHoldActive,
    _scheduleTurnGrace, _cancelTurnGrace, _commitTurn, _silenceWatchLoop,
    _doPostSpeechPause, _doTier1Nudge, _doTier2MoveOn, _fireNudge,
    doInterrupt,
  };
}
