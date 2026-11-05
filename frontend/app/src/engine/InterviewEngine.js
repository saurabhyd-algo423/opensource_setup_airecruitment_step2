import { interviewApi } from '../api/interviewApi.js';
import { PHASES } from './constants.js';
import { attachSttRecognizer } from './sttRecognizer.js';
import { attachAudioPipeline } from './audioPipeline.js';
import { attachMediaRecorderModule } from './mediaRecorderModule.js';
import { attachSilenceWatch } from './silenceWatch.js';
import { attachSseStream } from './sseStream.js';
import { attachIntegrityMonitor } from './integrityMonitor.js';
import { attachTabLockdown } from './tabLockdown.js';
import { TtsPlayer } from './ttsPlayer.js';

const CONNECTION_STORAGE_KEY = 'interview_conn_id';
export const RESUME_ID_STORAGE_KEY = 'interview_resume_id';
export const SESSION_ID_STORAGE_KEY = 'interview_session_id';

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
    this.refs = { camVideo: null, setupCamVideo: null, recCanvas: null };
    this._listeners = new Set();

    // ── runtime config (was server-templated CFG; now fetched from /api/config) ──
    this.cfg = { ttsVoice: '', speechRegion: '' };
    this.tts = null;

    // ── UI snapshot React renders from ──
    this.snapshot = {
      uiState: 'setup',              // 'setup' | 'interview' | 'ended'
      statusText: 'Not started', statusClass: '',
      timerText: '30:00', timerVisible: false,
      phaseBarVisible: false, phaseName: 'GREETING', phasePct: 0,
      micPillVisible: false, micDotClass: '', micText: '', micPartial: '', micPipActive: false, micLevel: 0,
      overlayVisible: false, overlayMsg: '',
      subtitleText: '',
      transcriptText: '',
      recBadgeVisible: false,
      candidatePipVisible: false,
      endBtnVisible: false,
      camOn: false, micOn: false,
      setupCamBtnActive: false, setupMicBtnActive: false, setupMicIndicatorActive: false,
      setupCamBtnDisabled: false, setupMicBtnDisabled: false,
      setupCamBtnText: 'Enable Camera', setupMicBtnText: 'Enable Microphone',
      setupDeviceErrorVisible: false,
      setupDeviceErrorMessages: [],
      setupDeviceRetryText: 'Retry',
      idError: '', setupError: '',
      integrityWarningVisible: false, integrityWarningText: '',
      lockdownToastVisible: false, lockdownToastTitle: '', lockdownToastBody: '',
      conflictModalVisible: false, conflictModalMessage: '',
      reconnectToastVisible: false, reconnectToastMessage: '',
      consentModalVisible: false, pendingResumeId: '',
    };

    // ════════════════════════════════════════════════════════════
    // STATE (ported from interview.js:1863-1994)
    // ════════════════════════════════════════════════════════════
    this.STATE = 'idle';
    this.sessionId = null;
    this.connectionId = null;   // per-tab identity for the single-device lock (sessionStorage-backed)
    this._reconnectToastTimer = null;
    this.speechCfg = null;
    this.recognizer = null;
    this.audioCtx = null;
    this.pushStream = null;
    this.micStream = null;
    this.camStream = null;
    this.camOn = false;
    this.micOn = false;
    this.setupMicStream = null;
    this._setupDeviceErrors = { camera: null, microphone: null };

    this.wordTicker = null;
    this.wasInterrupt = false;
    this.lastSubmittedText = '';
    this.submitLock = false;
    this.timerIv = null;
    this.pollIv = null;
    this.startEpoch = null;

    this._bgSaveIv = null;
    this._sessionTs = null;
    this._finishCalled = false;

    this._avatarSpeechResolve = null;
    this._pageWasRefreshed = false;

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
    this._lastSttSpeechMs = 0;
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
      attachSttRecognizer(this),
      attachAudioPipeline(this),
      attachMediaRecorderModule(this),
      attachSilenceWatch(this),
      attachSseStream(this),
      attachIntegrityMonitor(this),
      attachTabLockdown(this),
    );

    this._checkPageRefresh();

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

  /* The avatar word-ticker no longer exists; this stub keeps callers
     (silenceWatch.js) from throwing while remaining a harmless no-op. */
  stopWordTicker() {
    if (this.wordTicker) {
      clearInterval(this.wordTicker);
      this.wordTicker = null;
    }
  }

  async _loadConfig() {
    try {
      const cfg = await this.api.getConfig();
      if (!cfg.error) {
        this.cfg = {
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
    } catch (_) { /* _initSpeechConfig() will fetch a fresh one if this failed */ }
  }

  _ensureTtsPlayer() {
    if (this.tts) return this.tts;
    this.tts = new TtsPlayer({
      speechCfg: this.speechCfg,
      voice: this.cfg.ttsVoice,
      onSentenceStart: (text) => this.onAiSentenceStart(text),
      onSentenceEnd: (text) => this.onAiSentenceEnd(text),
    });
    return this.tts;
  }

  async _initSpeechConfig() {
    this.showOverlay('Fetching speech token…');
    const cached = this._prefetchedToken;
    const cachedIsFresh = cached && !cached.error && cached.expiresAt && (cached.expiresAt - Date.now() > 30000);
    const tok = cachedIsFresh ? cached : await this.api.getSpeechToken(true);
    this._prefetchedToken = null;
    if (tok.error) throw new Error(tok.error);

    this.speechCfg = window.SpeechSDK.SpeechConfig.fromAuthorizationToken(tok.token, this.cfg.speechRegion);
    this.speechCfg.speechSynthesisVoiceName = this.cfg.ttsVoice || 'en-US-JennyMultilingualNeural';
    this.speechCfg.speechRecognitionLanguage = 'en-US';

    if (this.tts) {
      this.tts.speechCfg = this.speechCfg;
      this.tts.voice = this.cfg.ttsVoice || 'en-US-JennyMultilingualNeural';
    }
  }

  onAiSentenceStart(text) {
    const isNewTurn = this.STATE !== 'speaking';
    this.STATE = 'speaking';
    this._aiSpeechStartMs = Date.now();
    this.showMicPill('speaking');
    this.setStatus('AI speaking…', 'active');
    /* Clear any previous transcript when a new AI turn begins. */
    if (isNewTurn) {
      this.setSnapshot({ transcriptText: '' });
    }
    const sentence = text || (this._isStreamingMode && this._speechQueue.length > 0 ? this._speechQueue[0] : '');
    if (sentence) {
      const prev = this.snapshot.transcriptText || '';
      this.setSnapshot({
        transcriptText: prev ? prev + ' ' + sentence : sentence,
        subtitleText: sentence,
      });
    } else if (this._isStreamingMode && this._speechQueue.length > 0) {
      this.setSnapshot({ subtitleText: this._speechQueue[0] });
    }
  }

  onAiSentenceEnd(_text) {
    this.stopWordTicker();
    this.setSnapshot({ subtitleText: '' });

    /* Streaming mode: pop finished sentence from queue */
    if (this._isStreamingMode) {
      if (this._speechQueue.length > 0) this._speechQueue.shift();
      this._speechPending = Math.max(0, this._speechPending - 1);
    }

    /* Legacy TTS promise (used for greeting) */
    if (this._avatarSpeechResolve) {
      const _res = this._avatarSpeechResolve;
      this._avatarSpeechResolve = null;
      _res();
      if (this.STATE === 'done' || this._finishCalled) return;
    }

    if (this.STATE === 'speaking') {
      if (this._isStreamingMode) {
        /* Wait until ALL sentences are done AND stream has ended */
        if (this._streamComplete && this._speechPending <= 0) {
          this._isStreamingMode = false;
          if (this._interviewEndedFlag && !this._finishCalled) {
            this.finishInterview();
          } else {
            this.wasInterrupt = false;
            this._startListening();
          }
        }
        /* Otherwise more sentences are queued — player auto-plays next */
      } else {
        /* Non-streaming mode (single speak) */
        this.wasInterrupt = false;
        this._startListening();
      }
    }
  }

  /* Go back to listening after an AI turn: clear the AI transcript so the
     candidate's text shows in the BotPanel transcript card. */
  _startListening() {
    this.setSnapshot({ transcriptText: '' });
    this.goListening(true);
  }

  /* ════════════════════════════════════════════════════════════════════
     UI HELPERS  (ported from interview.js:2520-2594)
     ════════════════════════════════════════════════════════════════════ */
  setStatus(txt, cls = '') { this.setSnapshot({ statusText: txt, statusClass: cls }); }
  showOverlay(msg) { this.setSnapshot({ overlayVisible: true, overlayMsg: msg }); }
  hideOverlay() { this.setSnapshot({ overlayVisible: false }); }

  showIdError(msg) { this.setSnapshot({ idError: msg }); }
  clearIdError() { this.setSnapshot({ idError: '' }); }

  /* ── Setup Device Error & Retry Management ── */
  showSetupDeviceError(device, message, retryHandler, retryLabel) {
    const devKey = (device === 'camera' || device === 'video') ? 'camera' : 'microphone';
    this._setupDeviceErrors[devKey] = {
      message,
      retryHandler,
      retryLabel: retryLabel || (devKey === 'camera' ? 'Retry Camera' : 'Retry Microphone'),
    };
    this._renderSetupDeviceError();
  }

  clearSetupDeviceError(device) {
    if (device) {
      const devKey = (device === 'camera' || device === 'video') ? 'camera' : 'microphone';
      delete this._setupDeviceErrors[devKey];
    } else {
      delete this._setupDeviceErrors.camera;
      delete this._setupDeviceErrors.microphone;
    }
    this._renderSetupDeviceError();
  }

  _renderSetupDeviceError() {
    const activeErrors = Object.entries(this._setupDeviceErrors)
      .filter(([_, val]) => Boolean(val && val.message));

    if (activeErrors.length === 0) {
      this.setSnapshot({
        setupDeviceErrorVisible: false,
        setupDeviceErrorMessages: [],
        setupDeviceRetryText: 'Retry',
      });
      return;
    }

    if (activeErrors.length === 1) {
      const [_, errInfo] = activeErrors[0];
      this.setSnapshot({
        setupDeviceErrorVisible: true,
        setupDeviceErrorMessages: [errInfo.message],
        setupDeviceRetryText: errInfo.retryLabel || 'Retry',
      });
    } else {
      this.setSnapshot({
        setupDeviceErrorVisible: true,
        setupDeviceErrorMessages: activeErrors.map(([_, e]) => e.message),
        setupDeviceRetryText: 'Retry Devices',
      });
    }
  }

  async retrySetupDevices() {
    const activeErrors = Object.entries(this._setupDeviceErrors)
      .filter(([_, val]) => Boolean(val && val.message));
    for (const [_, e] of activeErrors) {
      if (typeof e.retryHandler === 'function') {
        await e.retryHandler();
      }
    }
  }

  /* ── Single-device lock: per-tab connection identity ── */
  _getConnectionId() {
    if (this.connectionId) return this.connectionId;
    this.connectionId = sessionStorage.getItem(CONNECTION_STORAGE_KEY);
    if (!this.connectionId) {
      this.connectionId = crypto.randomUUID();
      sessionStorage.setItem(CONNECTION_STORAGE_KEY, this.connectionId);
    }
    return this.connectionId;
  }

  _checkPageRefresh() {
    if (typeof window === 'undefined' || typeof sessionStorage === 'undefined') return;
    const navigation = window.performance?.getEntriesByType('navigation')?.[0];
    const sessionId = sessionStorage.getItem(SESSION_ID_STORAGE_KEY);
    if (navigation?.type !== 'reload' || !sessionId) return;

    this._pageWasRefreshed = true;
    this.showReconnectToast(
      'You refreshed the page. We are resuming your interview from where you left off.',
    );
    this.api.reportIntegrityEvent({
      session_id: sessionId,
      event_type: 'page_refresh',
    }).then(({ status, data }) => {
      if (status < 200 || status >= 300) {
        throw new Error(data.error || `HTTP ${status}`);
      }
    }).catch((error) => {
      console.error('[Integrity] Failed to report page refresh:', error);
    });
  }

  showConflictModal(message) {
    this.setSnapshot({
      conflictModalVisible: true,
      conflictModalMessage: message ||
        'The interview session is currently running in another browser tab or device. Please close that window or tab first before continuing here.',
    });
    this._lockdownExitFullscreen();
  }

  closeConflictModal() { this.setSnapshot({ conflictModalVisible: false }); }

  /** "Check & Resume Interview" button on the conflict modal — re-attempts
   * with the same candidate ID that triggered the conflict. */
  retryStartInterviewFromConflict() {
    this.closeConflictModal();
    const tts = this._ensureTtsPlayer();
    tts.unlock().catch(err => console.warn('[TTS] unlock error on conflict retry:', err));
    return this.startInterview(this._lastResumeId || '');
  }

  /* ── Reconnect / resumption alert banner ── */
  showReconnectToast(msg) {
    if (this._reconnectToastTimer) { clearTimeout(this._reconnectToastTimer); this._reconnectToastTimer = null; }
    this.setSnapshot({ reconnectToastVisible: true, reconnectToastMessage: msg });
    this._reconnectToastTimer = setTimeout(() => this.dismissReconnectToast(), 12000);
  }

  dismissReconnectToast() { this.setSnapshot({ reconnectToastVisible: false }); }

  showMicPill(dotCls, partialText) {
    if (dotCls === 'listening') {
      this.setSnapshot({ micPillVisible: true, micDotClass: dotCls, micText: 'Listening — speak anytime', micPartial: partialText || '' });
    } else if (dotCls === 'speaking') {
      this.setSnapshot({ micPillVisible: true, micDotClass: dotCls, micText: 'AI speaking — just talk to interrupt', micPartial: partialText || '' });
    } else if (dotCls === 'thinking') {
      this.setSnapshot({ micPillVisible: true, micDotClass: dotCls, micText: 'Processing…' });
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
      const { status, data: d } = await this.api.sessionStatus(this.sessionId, this._getConnectionId());
      if (status === 409 || d.conflict === true) {
        this.showConflictModal(d.error);
        if (this.pollIv) { clearInterval(this.pollIv); this.pollIv = null; }
        return;
      }
      if (d.error) return;
      this.setSnapshot({
        phaseName: d.phase.replace(/_/g, ' '),
        phasePct: Math.min(100, ((d.phase_index + 1) / PHASES.length) * 100),
      });
      if (!d.active && !this._finishCalled) this.finishInterview();
    } catch (e) { console.warn('[poll]', e); }
  }

  /* ════════════════════════════════════════════════════════════════════
     CONSENT GATE  — validates input then opens the consent modal.
     Called by CandidateIdForm via actions.requestStartInterview().
     ════════════════════════════════════════════════════════════════════ */
  requestStartInterview(resumeId) {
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

    // All pre-checks passed — store the candidate ID and show the consent modal
    this._pendingResumeId = id;
    this.setSnapshot({ consentModalVisible: true, pendingResumeId: id });
  }

  /** Called when the candidate checks the box and clicks "Agree & continue". */
  async confirmConsent() {
    const resumeId = this._pendingResumeId || this.snapshot.pendingResumeId;
    this._consentTimestamp = new Date().toISOString();
    this.setSnapshot({ consentModalVisible: false, pendingResumeId: '' });

    /* Fullscreen must fire synchronously in the same click-gesture tick as
       confirmConsent() is triggered by the button click, so we request it
       immediately here before any async work begins. */
    this._lockdownRequestNotifyPermission().then((permission) => {
      if (permission === 'denied') {
        console.info('[Lockdown] Desktop reminders were not permitted; in-page reminders remain available.');
      }
    });
    this._lockdownEnterFullscreen().catch(err =>
      console.warn('[Lockdown] Fullscreen request on consent confirm:', err)
    );

    // Unlock Web Audio context in the direct user click gesture
    const tts = this._ensureTtsPlayer();
    await tts.unlock();

    this.startInterview(resumeId);
  }

  /** Called when the candidate clicks "Decline". */
  declineConsent() {
    this._pendingResumeId = null;
    this._consentTimestamp = null;
    this.setSnapshot({
      consentModalVisible: false,
      pendingResumeId: '',
      setupError: 'You declined the interview monitoring consent. Consent is required to proceed.',
    });
  }

  /* ════════════════════════════════════════════════════════════════════
     START INTERVIEW  (ported from interview.js:3686-3791)
     Now called only after consent is confirmed.
     ════════════════════════════════════════════════════════════════════ */
  async startInterview(resumeId) {
    const id = (resumeId || '').trim();
    this._lastResumeId = id;   // so the conflict modal's retry button can re-attempt with the same ID

    this.setSnapshot({ setupError: '' });
    this.clearIdError();

    // Guard: should never be reached unconsented, but kept as a safety net
    if (!id) { this.showIdError('Candidate ID is required.'); return; }
    if (!this.camOn || !this.micOn) {
      this.setSnapshot({ setupError: 'Please enable your camera and microphone before starting the interview.' });
      return;
    }

    /* Fullscreen was already requested synchronously in confirmConsent().
       The second attempt here is a safety net for the conflict-modal retry
       path (retryStartInterviewFromConflict), where there is a fresh click. */
    this._lockdownEnterFullscreen().catch(err => {
      console.warn('[Lockdown] Fullscreen request on start:', err);
    });

    for (let i = 0; i < 50; i++) {
      if (typeof window.SpeechSDK !== 'undefined') break;
      await new Promise(r => setTimeout(r, 100));
    }
    if (typeof window.SpeechSDK === 'undefined') {
      alert('Azure Speech SDK has not loaded.\nDisable ad-blocker and refresh.');
      return;
    }

    this.setStatus('Initializing…', '');

    const currentConnectionId = this._getConnectionId();

    try {
      this.showOverlay('Fetching candidate data from database…');
      const { status, data } = await this.api.startInterview(id, currentConnectionId, this._consentTimestamp);
      if (status === 409 || data.conflict === true) {
        this.showConflictModal(data.error);
        throw new Error('__SESSION_CONFLICT__');
      }

      if (status < 200 || status >= 300) {
        throw new Error(data.error || `Interview start failed (HTTP ${status})`);
      }

      if (data.error) throw new Error(data.error);
      this.sessionId = data.session_id;

      sessionStorage.setItem(RESUME_ID_STORAGE_KEY, id);
      sessionStorage.setItem(SESSION_ID_STORAGE_KEY, this.sessionId);

      await this._lockdownEnterFullscreen().catch(err => {
        console.warn('[Lockdown] Fullscreen request after confirmed start:', err);
      });

      if (data.avatar && data.avatar.tts_voice) {
        this.cfg.ttsVoice = data.avatar.tts_voice;
        console.log('[TTS] Voice loaded from Cosmos DB:', this.cfg.ttsVoice);
      } else {
        console.log('[TTS] Using default/env voice:', this.cfg.ttsVoice || 'en-US-JennyMultilingualNeural');
      }

      this.showOverlay('Requesting microphone access…');
      /* Release setup mic stream if user pre-enabled it — buildAudioPipeline will re-acquire */
      if (this.setupMicStream) { this.setupMicStream.getTracks().forEach(t => t.stop()); this.setupMicStream = null; }
      await this.buildAudioPipeline();

      await this._initSpeechConfig();
      const tts = this._ensureTtsPlayer();
      await tts.unlock();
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
        this._startIntegrityMonitor();
      }

      // ── Tab-switch / fullscreen lockdown ──────────────────────────────
      // Requests fullscreen again if the immediate attempt above didn't take,
      // then arms the non-terminal fullscreen and tab-switch event listeners.
      await this._lockdownActivate(this.sessionId);

      this.hideOverlay();

      /* Start composited recording after a short delay so the TTS player's
         audio graph is fully unlocked before we tap its output stream. */
      setTimeout(() => this.startRecording(), 1500);

      /* ── Session resumption handling ── */
      if (data.is_resumed) {
        console.log('[Resume] Session resumed successfully:', data);
        if (typeof data.current_phase === 'number' && PHASES[data.current_phase]) {
          this.setSnapshot({
            phaseName: PHASES[data.current_phase].replace(/_/g, ' '),
            phasePct: Math.min(100, ((data.current_phase + 1) / PHASES.length) * 100),
          });
        }
        this.showReconnectToast(
          this._pageWasRefreshed
            ? 'You refreshed the page. We are resuming your interview from where you left off.'
            : data.reconnect_warning,
        );
      }
      this._pageWasRefreshed = false;

      this.startEpoch = Date.now() - ((data.elapsed_seconds || 0) * 1000);
      this.timerIv = setInterval(() => this.tickTimer(), 1000);
      this.pollIv = setInterval(() => this.pollStatus(), 5000);

      this.startSTT();
      this._startTokenRefresh();   // proactive 8-min token renewal — prevents STT auth expiry

      if (data.greeting) {
        this.setStatus('AI speaking…', 'active');
        await this.tts.speak(data.greeting);
        if (this.STATE !== 'listening' && this.STATE !== 'done') {
          this.goListening(true);
        }
      } else {
        this.goListening(true);
      }

    } catch (e) {
      console.error('[startInterview]', e);
      this._lockdownDeactivate();
      const errMsg = e.message || 'Unknown error';
      if (e.message === '__SESSION_CONFLICT__') {
        this.setStatus('Session already active', 'error');
        this.hideOverlay();
        return;
      }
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
      if (this.tts) this.tts.cancel();
      this._speechQueue = [];
      this._speechPending = 0;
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
    this._stopIntegrityMonitor();
    this._lockdownDeactivate();  // exit fullscreen, clear all lockdown timers & listeners
    sessionStorage.removeItem(SESSION_ID_STORAGE_KEY);
    sessionStorage.removeItem(RESUME_ID_STORAGE_KEY);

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
    if (this._micLevelIv) { clearInterval(this._micLevelIv); this._micLevelIv = null; }
    this._micAnalyser = null;

    /* ── 6. Dispose TTS player (fire-and-forget, silent) ─────────────────── */
    if (this.tts) {
      try { this.tts.dispose(); } catch {}
      this.tts = null;
    }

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

      /* Replace the saving overlay with the dedicated exit screen. */
      this.hideOverlay();
      this.setSnapshot({ uiState: 'ended' });
    })();
  }
}