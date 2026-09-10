import { interviewApi } from '../api/interviewApi.js';
import { PHASES } from './constants.js';
import { attachAvatarSession } from './avatarSession.js';
import { attachSttRecognizer } from './sttRecognizer.js';
import { attachAudioPipeline } from './audioPipeline.js';
import { attachMediaRecorderModule } from './mediaRecorderModule.js';
import { attachSilenceWatch } from './silenceWatch.js';
import { attachSseStream } from './sseStream.js';

/**
 * InterviewEngine — a faithful, mostly line-by-line port of the live vanilla-JS
 * interview.js (its module-level `let` variables become instance fields here,
 * addressed via `this.` instead of bare identifiers). React's job is limited to
 * rendering `snapshot` and handing this engine refs to the video/canvas DOM
 * nodes it needs to control directly (WebRTC / MediaRecorder require real
 * element handles, not declarative props).
 *
 * The six `attach*` modules mix their methods onto this instance (via
 * Object.assign) so they can share engine state exactly like the original
 * functions shared module-level variables — same fields, same order of
 * operations, just namespaced under `this`.
 */
export class InterviewEngine {
  constructor() {
    this.api = interviewApi;

    // ── refs to DOM nodes React mounts (video/canvas elements) ──
    this.refs = { avatarVideo: null, camVideo: null, setupCamVideo: null, recCanvas: null };
    this._listeners = new Set();

    // ── runtime config (was server-templated CFG; now fetched from /api/config) ──
    this.cfg = { avatarCharacter: '', avatarStyle: '', ttsVoice: '', speechRegion: '' };

    // ── UI snapshot React renders from ──
    this.snapshot = {
      uiState: 'setup',              // 'setup' | 'interview' | 'ended'
      statusText: 'Not started', statusClass: '',
      timerText: '30:00', timerVisible: false,
      phaseBarVisible: false, phaseName: 'GREETING', phasePct: 0,
      micPillVisible: false, micDotClass: '', micText: '', micPartial: '', micPipActive: false,
      overlayVisible: false, overlayMsg: '',
      subtitleText: '',
      recBadgeVisible: false,
      avatarVideoVisible: false,
      candidatePipVisible: false,
      endBtnVisible: false,
      camOn: false, micOn: false,
      setupCamBtnActive: false, setupMicBtnActive: false, setupMicIndicatorActive: false,
      idError: '', setupError: '',
    };

    // ════════════════════════════════════════════════════════════
    // STATE (ported from interview.js:1863-1994)
    // ════════════════════════════════════════════════════════════
    this.STATE = 'idle';
    this.sessionId = null;
    this.clientId = null;
    this.avatarSynth = null;
    this.speechCfg = null;
    this.recognizer = null;
    this.audioCtx = null;
    this.pushStream = null;
    this.micStream = null;
    this.camStream = null;
    this.camOn = false;
    this.micOn = false;
    this.setupMicStream = null;
    this.avatarPC = null;

    this.currentWordIdx = 0;
    this.wordTicker = null;
    this.wasInterrupt = false;
    this.lastSubmittedText = '';
    this.submitLock = false;
    this.timerIv = null;
    this.pollIv = null;
    this.startEpoch = null;
    this.currentSubtitleSentences = [];

    this._bgSaveIv = null;
    this._sessionTs = null;
    this._finishCalled = false;
    this._emergencySaveLock = false;

    this._avatarSpeechResolve = null;

    this._speechQueue = [];
    this._speechPending = 0;
    this._streamComplete = false;
    this._interviewEndedFlag = false;
    this._isStreamingMode = false;

    this._candidateTurnFinal = '';
    this._candidateTurnPartial = '';
    this._aiInterruptWordCount = 0;
    this._aiInterruptInFlight = false;
    this._aiInterruptTriggered = false;

    this._lastEnergyMs = 0;
    this._hadEnergyThisTurn = false;
    this._accumulatedSpeech = '';
    this._silenceWatchIv = null;
    this._silenceCumulMs = 0;
    this._silenceTier = 0;
    this._postSpeechDone = false;
    this._nudgeInFlight = false;

    this._vadSocket = null;
    this._vadConnected = false;

    this._prosodyHoldMs = 0;
    this._fillerHoldMs = 0;

    this._turnGraceTimer = null;
    this._turnGraceStartMs = 0;

    this._aiSpeechStartMs = 0;

    this._prefetchedToken = null;

    this._tokenRefreshTimer = null;
    this._sttCancelCount = 0;

    this.mediaRecorder = null;
    this.recordedChunks = [];
    this.canvasDrawLoop = null;
    this.recAudioCtx = null;
    this.recDestination = null;

    // ── mix in the ported behavior modules ──
    Object.assign(this,
      attachAvatarSession(this),
      attachSttRecognizer(this),
      attachAudioPipeline(this),
      attachMediaRecorderModule(this),
      attachSilenceWatch(this),
      attachSseStream(this),
    );

    // ── kick off the two fire-and-forget requests the original page did at script load ──
    this._loadConfig();
    this._prefetchSpeechToken();
  }

  // ── React bridge ──
  attachRefs(refs) { this.refs = refs; }
  subscribe(fn) { this._listeners.add(fn); return () => this._listeners.delete(fn); }
  setSnapshot(partial) {
    this.snapshot = { ...this.snapshot, ...partial };
    for (const fn of this._listeners) fn(this.snapshot);
  }

  async _loadConfig() {
    try {
      const cfg = await this.api.getConfig();
      if (!cfg.error) {
        this.cfg = {
          avatarCharacter: cfg.avatar_character,
          avatarStyle: cfg.avatar_style,
          ttsVoice: cfg.tts_voice,
          speechRegion: cfg.speech_region,
        };
      }
    } catch (_) { /* startInterview will still work off whatever Cosmos DB returns */ }
  }

  /* ── Pre-cached speech token (fetched on page load) ── */
  async _prefetchSpeechToken() {
    try {
      const t = await this.api.getSpeechToken();
      if (!t.error) {
        this._prefetchedToken = t;
        console.log('[Prefetch] Speech token cached, expiresAt:', new Date(t.expiresAt).toISOString());
      }
    } catch (_) { /* setupAvatar() will fetch a fresh one if this failed */ }
  }

  /* ════════════════════════════════════════════════════════════════════
     UI HELPERS  (ported from interview.js:2520-2594)
     ════════════════════════════════════════════════════════════════════ */
  setStatus(txt, cls = '') { this.setSnapshot({ statusText: txt, statusClass: cls }); }
  showOverlay(msg) { this.setSnapshot({ overlayVisible: true, overlayMsg: msg }); }
  hideOverlay() { this.setSnapshot({ overlayVisible: false }); }

  showIdError(msg) { this.setSnapshot({ idError: msg }); }
  clearIdError() { this.setSnapshot({ idError: '' }); }

  showMicPill(dotCls, partialText) {
    if (dotCls === 'listening') {
      this.setSnapshot({ micPillVisible: true, micDotClass: dotCls, micText: 'Listening — speak anytime', micPartial: partialText || '' });
    } else if (dotCls === 'speaking') {
      this.setSnapshot({ micPillVisible: true, micDotClass: dotCls, micText: 'Avatar speaking — just talk to interrupt', micPartial: partialText || '' });
    } else if (dotCls === 'thinking') {
      this.setSnapshot({ micPillVisible: true, micDotClass: dotCls, micText: 'Processing…', micPartial: '' });
    } else {
      this.setSnapshot({ micPillVisible: false });
    }
  }

  tickTimer() {
    if (!this.startEpoch) return;
    const rem = Math.max(0, 30 * 60 - Math.floor((Date.now() - this.startEpoch) / 1000));
    this.setSnapshot({
      timerText: `${String(Math.floor(rem / 60)).padStart(2, '0')}:${String(rem % 60).padStart(2, '0')}`,
    });
  }

  async pollStatus() {
    if (!this.sessionId) return;
    try {
      const d = await this.api.sessionStatus(this.sessionId);
      if (d.error) return;
      this.setSnapshot({
        phaseName: d.phase.replace(/_/g, ' '),
        phasePct: Math.min(100, ((d.phase_index + 1) / PHASES.length) * 100),
      });
      if (!d.active && !this._finishCalled) this.finishInterview();
    } catch (e) { console.warn('[poll]', e); }
  }

  /* ════════════════════════════════════════════════════════════════════
     START INTERVIEW  (ported from interview.js:3686-3791)
     ════════════════════════════════════════════════════════════════════ */
  async startInterview(resumeId) {
    for (let i = 0; i < 50; i++) {
      if (typeof window.SpeechSDK !== 'undefined') break;
      await new Promise(r => setTimeout(r, 100));
    }
    if (typeof window.SpeechSDK === 'undefined') {
      alert('Azure Speech SDK has not loaded.\nDisable ad-blocker and refresh.');
      return;
    }

    const id = (resumeId || '').trim();
    const uuidRe = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i;

    this.setSnapshot({ setupError: '' });
    this.clearIdError();

    if (!id) { this.showIdError('Candidate ID is required.'); return; }
    if (!uuidRe.test(id)) {
      this.showIdError('Invalid Candidate ID — must contain a UUID. Visit /api/debug/resumes to see real IDs.');
      return;
    }
    if (!this.camOn || !this.micOn) {
      this.setSnapshot({ setupError: 'Please enable your camera and microphone before starting the interview.' });
      return;
    }

    this.setStatus('Initializing…', '');

    try {
      this.showOverlay('Fetching candidate data from database…');
      const data = await this.api.startInterview(id);

      if (data.error) throw new Error(data.error);
      this.sessionId = data.session_id;

      // Avatar config comes from Cosmos DB resume metadata with lowercase keys:
      // { avatar_character, avatar_style, tts_voice }
      if (data.avatar && data.avatar.avatar_character) {
        // Azure TTS Avatar SDK is case-sensitive: "lisa" fails silently, "Lisa" works.
        // Normalise to Title Case (first letter upper, rest lower) for every character name.
        const raw = data.avatar.avatar_character;
        this.cfg.avatarCharacter = raw.charAt(0).toUpperCase() + raw.slice(1).toLowerCase();
        if (data.avatar.avatar_style) this.cfg.avatarStyle = data.avatar.avatar_style;
        if (data.avatar.tts_voice) this.cfg.ttsVoice = data.avatar.tts_voice;
        console.log('[Avatar] Config loaded from Cosmos DB:',
          this.cfg.avatarCharacter, this.cfg.avatarStyle, this.cfg.ttsVoice);
      } else {
        console.warn('[Avatar] No avatar metadata in Cosmos DB response — using .env defaults:',
          this.cfg.avatarCharacter, this.cfg.avatarStyle, this.cfg.ttsVoice);
      }

      this.showOverlay('Requesting microphone access…');
      /* Release setup mic stream if user pre-enabled it — buildAudioPipeline will re-acquire */
      if (this.setupMicStream) { this.setupMicStream.getTracks().forEach(t => t.stop()); this.setupMicStream = null; }
      await this.buildAudioPipeline();
      await this.setupAvatar();
      this.setupRecognizer();

      /* ── Transition: setup → interview ── */
      this.setSnapshot({
        uiState: 'interview',
        phaseBarVisible: true,
        timerVisible: true,
        endBtnVisible: true,
      });

      /* If camera was ON in setup, move it to interview PIP */
      if (this.camOn && this.camStream) {
        if (this.refs.camVideo?.current) this.refs.camVideo.current.srcObject = this.camStream;
        this._activatePIP();
      }

      this.hideOverlay();

      /* Start composited recording after a short delay so the avatar's
         WebRTC video and audio tracks are fully established before we
         try to tap them. Without this, srcObject may have no audio tracks yet. */
      setTimeout(() => this.startRecording(), 1500);

      this.startEpoch = Date.now();
      this.timerIv = setInterval(() => this.tickTimer(), 1000);
      this.pollIv = setInterval(() => this.pollStatus(), 5000);

      this.startSTT();
      this._startTokenRefresh();   // proactive 8-min token renewal — prevents STT auth expiry

      if (data.greeting) {
        this.setStatus('Avatar speaking…', 'active');
        await this.speakText(data.greeting);
      } else {
        this.goListening();
      }

    } catch (e) {
      console.error('[startInterview]', e);
      const errMsg = e.message || 'Unknown error';
      this.setStatus('Error', 'error');
      this.hideOverlay();
      if (this.snapshot.uiState === 'setup') {
        this.setSnapshot({ setupError: 'Failed to start interview: ' + errMsg });
      } else {
        alert('Failed to start interview:\n\n' + errMsg);
      }
      throw e;
    }
  }

  /* ════════════════════════════════════════════════════════════════════
     END INTERVIEW  (ported from interview.js:3796-3949)
     ════════════════════════════════════════════════════════════════════ */
  async endInterview() {
    if (!confirm('End the interview now?')) return;
    if (this.STATE === 'speaking') {
      try { await this.avatarSynth.stopSpeakingAsync(); } catch (_) { }
    }
    this.STATE = 'thinking';
    await this.handleUserInput('end interview');
  }

  async finishInterview() {
    if (this._finishCalled) return;
    this._finishCalled = true;

    /*
     * Called the moment TurnEnd fires after the avatar's closing remark —
     * i.e. the avatar has FULLY finished speaking.
     *
     * UI contract:
     *   • Camera + mic pill disappear immediately (no delay).
     *   • Status badge shows "Interview completed." right away.
     *   • All uploads (transcription, recording, evaluation) run silently
     *     in the background — no "Saving…" or progress text shown to user.
     */

    /* ── 1. Lock state + stop all UI intervals ───────────────────────────── */
    this.STATE = 'done';
    clearInterval(this.timerIv);
    clearInterval(this.pollIv);
    this._stopBackgroundSaves();
    this.stopWordTicker();
    this._stopSilenceWatch();
    this._cancelTurnGrace('finishInterview');
    this._stopTokenRefresh();   // clear 8-min token refresh — interview is over

    /* ── 2. Immediate UI cleanup — happens before any async work ─────────── */
    this.setSnapshot({ subtitleText: '', endBtnVisible: false });
    this.showMicPill('');
    this.setStatus('Interview completed.');   // final status — never changes again

    /* ── 3. Stop MediaRecorder FIRST — while mic, camera, and avatar tracks
            are still alive. This ensures the WebM container gets a proper
            end-of-stream marker and all frames/audio are flushed. ────────── */
    if (this.mediaRecorder && this.mediaRecorder.state === 'recording') {
      try {
        await new Promise(resolve => {
          this.mediaRecorder.onstop = resolve;
          this.mediaRecorder.stop();
        });
        /* Give ondataavailable one tick to fire for the very last chunk */
        await new Promise(r => setTimeout(r, 200));
        console.log('[Finish] MediaRecorder stopped cleanly — chunks:', this.recordedChunks.length);
      } catch (e) {
        console.warn('[Finish] MediaRecorder stop error:', e);
      }
    }
    if (this.canvasDrawLoop) { cancelAnimationFrame(this.canvasDrawLoop); this.canvasDrawLoop = null; }
    this.setSnapshot({ recBadgeVisible: false });

    /* ── 4. NOW safe to kill camera — recording already captured everything ── */
    this._shutCamera();
    console.log('[Finish] Camera off');

    /* ── 5. Stop STT + mic audio pipeline ───────────────────────────────── */
    try { if (this.recognizer) await this.recognizer.stopContinuousRecognitionAsync(); } catch (_) { }
    try { if (this.pushStream) { this.pushStream.close(); this.pushStream = null; } } catch (_) { }
    try { if (this.audioCtx) { this.audioCtx.close(); this.audioCtx = null; } } catch (_) { }
    if (this.micStream) { this.micStream.getTracks().forEach(t => t.stop()); this.micStream = null; }

    /* ── 6. Release avatar connection (fire-and-forget, silent) ─────────── */
    if (this.clientId) this.api.releaseClient(this.clientId);
    if (this.avatarSynth) { try { this.avatarSynth.close(); } catch (_) { } this.avatarSynth = null; }
    this.avatarPC = null;

    /* ── 7. Background saves — all silent, no UI updates ────────────────────
            Runs async without await so the UI is never blocked.
            Order matters: transcription first (sets final_folder_ts on server),
            then recording (uses that ts for blob naming), then evaluation.     */
    (async () => {
      /* Show saving overlay to candidate */
      this.showOverlay('Please wait — securing your session…');

      /* 7a. Save transcription (JSON) */
      if (this.sessionId) {
        try {
          this.showOverlay('Verifying session integrity… (1/3)');
          const d = await this.api.saveTranscription(this.sessionId, 'final');
          console.log('[Finish] Transcription ✓ turns:', d.turns_saved, '| folder:', d.folder);
        } catch (e) {
          console.warn('[Finish] Transcription save failed:', e);
        }
      }

      /* 7b. Trigger AI evaluation (PDF) — awaited so WebM upload follows after */
      this.showOverlay('Processing session data… (2/3)');
      console.log('[Finish] Triggering AI Evaluation...');
      if (this.sessionId) {
        try {
          const data = await this.api.finalizeInterview(this.sessionId);
          console.log('[Finish] Evaluation queued:', data);
        } catch (err) {
          console.error('[Finish] Evaluation trigger failed:', err);
        }
      }

      /* 7c. Upload full recording (WebM) */
      if (this.sessionId && this.recordedChunks.length) {
        this.showOverlay('Encrypting and transmitting session media… (3/3)');
        const mime = (this.mediaRecorder && this.mediaRecorder.mimeType) || 'video/webm';
        const fullBlob = new Blob(this.recordedChunks, { type: mime });
        console.log(`[Finish] Uploading full recording: ${(fullBlob.size / 1024 / 1024).toFixed(2)} MB`);
        const fd = new FormData();
        fd.append('session_id', this.sessionId);
        fd.append('recording', fullBlob, `recording_${this._sessionTs || 'final'}.webm`);
        try {
          const res = await this.api.uploadRecording(fd);
          const data = await res.json();
          if (res.ok) {
            console.log(`[Finish] Recording uploaded ✓ → ${data.blob?.blob_url}`);
          } else {
            console.error('[Finish] Recording upload failed:', data.error || data);
          }
        } catch (err) {
          console.error('[Finish] Recording upload error:', err);
        }
      } else {
        console.warn('[Finish] No recording chunks to upload');
      }

      if (this.recAudioCtx) { this.recAudioCtx.close().catch(() => { }); this.recAudioCtx = null; this.recDestination = null; }

      this.showOverlay('Interview complete. Thank you — you may now close this tab.');
      console.log('[Finish] All background saves complete');

      /* Replace the saving overlay with the dedicated exit screen */
      this.hideOverlay();
      this.setSnapshot({ uiState: 'ended' });
    })();
  }
}
