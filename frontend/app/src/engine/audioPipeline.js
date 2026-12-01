import { io } from 'socket.io-client';
import { SILENCE_BUFFER } from './constants.js';
import { checkMediaDeviceAvailability } from './deviceChecker.js';

/**
 * audioPipeline.js — mic capture → AudioWorklet (PCM + VAD framing) → selected
 * STT provider, plus the server-side Silero VAD socket, and the setup-
 * screen camera/mic preview toggles. Ported from interview.js's
 * `_connectVadSocket()` / `buildAudioPipeline()` / `toggleSetupCamera()` /
 * `toggleSetupMic()` and their `_shut*` helpers.
 */
export function attachAudioPipeline(engine) {
  /* ── Silero VAD socket — connects once, forwards downsampled frames to
     the server-side Silero model, receives is_speech/prob verdicts that
     drive the silence-watch timers (replaces local RMS energy). ── */
  function _connectVadSocket() {
    if (engine._vadSocket) return;
    engine._vadSocket = io('/vad', { transports: ['websocket'] });

    engine._vadSocket.on('connect', () => {
      engine._vadConnected = true;
      console.log('[VAD] Silero socket connected');
    });
    engine._vadSocket.on('disconnect', () => {
      engine._vadConnected = false;
      console.warn('[VAD] Silero socket disconnected');
    });
    engine._vadSocket.on('vad_result', ({ is_speech, pitch_trend, energy_trend, prosody_hold }) => {
      if (is_speech) {
        engine._lastVadSpeechMs = Date.now();
        console.log(`[DIAG-STT] VAD speech=true at ${engine._lastVadSpeechMs}`);
        if (engine.STATE === 'listening') {
          engine._lastEnergyMs = engine._lastVadSpeechMs;
          engine._hadEnergyThisTurn = true;
        }
      }
      if (engine.STATE !== 'listening') return;
      /* ── Approach 4: prosody cue from vad-server.py ──
         A rising pitch contour (not fading in energy) means "still talking"
         even through a brief VAD-silent gap — refresh the hold, don't touch
         _lastEnergyMs/_hadEnergyThisTurn so submission logic is unaffected. */
      if (prosody_hold) {
        engine._prosodyHoldMs = Date.now();
        engine._cancelTurnGrace('prosody cue (rising pitch, not fading)');
        console.log(`[Prosody] hold — pitch_trend=${pitch_trend} energy_trend=${energy_trend}`);
      }
    });
  }

  async function buildAudioPipeline() {
    _connectVadSocket();
    engine.micStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true, noiseSuppression: true,
        autoGainControl: true, channelCount: 1, sampleRate: 48000
      }
    });
    console.log('[Mic] Acquired');

    engine.audioCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 48000 });
    if (engine.audioCtx.state === 'suspended') await engine.audioCtx.resume();

    const src = engine.audioCtx.createMediaStreamSource(engine.micStream);
    const hp = engine.audioCtx.createBiquadFilter();
    hp.type = 'highpass'; hp.frequency.value = 80; hp.Q.value = 0.7;
    const comp = engine.audioCtx.createDynamicsCompressor();
    comp.threshold.value = -24; comp.knee.value = 10;
    comp.ratio.value = 4; comp.attack.value = 0.003; comp.release.value = 0.1;

    /* ── Mic level for the BotPanel volume meter (tap off the source, does
       not alter the VAD/STT chain) ── */
    const micAnalyser = engine.audioCtx.createAnalyser();
    micAnalyser.fftSize = 256;
    micAnalyser.smoothingTimeConstant = 0.4;
    src.connect(micAnalyser);
    engine._micAnalyser = micAnalyser;
    engine._micLevelIv = setInterval(() => {
      try {
        const buf = new Float32Array(micAnalyser.frequencyBinCount);
        micAnalyser.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) { sum += buf[i] * buf[i]; }
        const rms = Math.sqrt(sum / buf.length);
        /* 0-100 scale, tuned so normal speech lights up the meter */
        const level = Math.round(Math.min(100, rms * 220));
        engine.setSnapshot({ micLevel: level });
      } catch (_) { /* best-effort only */ }
    }, 100);

    // vite.config.js sets base: '/static/dist/' so the build matches where Flask
    // serves it from — a hardcoded '/vad-processor.js' 404s in both dev and prod.
    await engine.audioCtx.audioWorklet.addModule(`${import.meta.env.BASE_URL}vad-processor.js`);
    const worklet = new AudioWorkletNode(engine.audioCtx, 'vad-processor');
    src.connect(hp); hp.connect(comp); comp.connect(worklet);
    /* Keep the input-only worklet in the rendered graph so its process()
       callbacks run; the processor leaves its output silent. */
    worklet.connect(engine.audioCtx.destination);

    if (engine.cfg.sttProvider === 'azure') {
      engine.pushStream = window.SpeechSDK.AudioInputStream.createPushStream(
        window.SpeechSDK.AudioStreamFormat.getWaveFormatPCM(48000, 16, 1)
      );
    }
    worklet.port.onmessage = ({ data }) => {
      /* ── PCM: forward to the active STT provider ── */
      if (data.type === 'pcm') {
        if (engine.STATE === 'listening' || engine.STATE === 'speaking') {
          if (engine.cfg.sttProvider === 'azure') {
            engine.pushStream?.write(data.buffer.buffer);
          } else if (engine.sttSocket?.connected) {
            engine.sttSocket.emit('audio_chunk', data.buffer.buffer);
          }
        } else if (engine.STATE === 'thinking') {
          if (engine.cfg.sttProvider === 'azure') {
            engine.pushStream?.write(SILENCE_BUFFER);
          }
        }
        return;
      }

      /* ── VAD: forward downsampled frame to server-side Silero ── */
      if (data.type === 'vad_chunk' &&
          (engine.STATE === 'listening' || engine.STATE === 'speaking') &&
          engine._vadConnected) {
        engine._vadSocket.emit('audio_chunk', data.buffer.buffer);
      }
    };
    console.log('[Audio] Pipeline ready');
  }

  /* ════════════════════════════════════════════════════════════════════
     SETUP SCREEN CAMERA  (starts before interview)
     ════════════════════════════════════════════════════════════════════ */
  async function toggleSetupCamera() {
    if (!engine.camOn) {
      engine.setSnapshot({
        setupCamBtnText: 'Checking Camera…',
        setupCamBtnDisabled: true,
      });

      engine.clearSetupDeviceError('camera');

      const result = await checkMediaDeviceAvailability('camera');

      engine.setSnapshot({
        setupCamBtnDisabled: false,
      });

      if (result.ok) {
        engine.camStream = result.stream;
        const setupVid = engine.refs.setupCamVideo?.current;
        if (setupVid) {
          setupVid.srcObject = engine.camStream;
          setupVid.play().catch(() => {});
        }
        engine.camOn = true;
        engine.setSnapshot({
          camOn: true,
          setupCamBtnActive: true,
          setupCamBtnText: 'Disable Camera',
        });
        engine.clearSetupDeviceError('camera');
        console.log('[Camera] ON (setup screen)');
      } else {
        engine.camOn = false;
        engine.setSnapshot({
          setupCamBtnActive: false,
          setupCamBtnText: 'Enable Camera',
        });
        engine.showSetupDeviceError(
          'camera',
          result.message,
          () => engine.toggleSetupCamera(),
          'Retry Camera'
        );
        console.warn('[Camera] Failed availability check:', result);
      }
    } else {
      _shutCamera();
      engine.clearSetupDeviceError('camera');
    }
  }

  function _shutCamera() {
    if (engine.camStream) { engine.camStream.getTracks().forEach(t => t.stop()); engine.camStream = null; }
    const setupVid = engine.refs.setupCamVideo?.current;
    if (setupVid) setupVid.srcObject = null;
    const camVid = engine.refs.camVideo?.current;
    if (camVid) camVid.srcObject = null;

    engine.camOn = false;
    engine.setSnapshot({
      camOn: false,
      setupCamBtnActive: false,
      setupCamBtnText: 'Enable Camera',
      candidatePipVisible: false,
      micPipActive: false,
    });
    console.log('[Camera] OFF');
  }

  function _activatePIP() {
    /* Feed the interview PIP */
    const camVid = engine.refs.camVideo?.current;
    if (camVid) {
      camVid.srcObject = engine.camStream;
      camVid.play().catch(() => {});
    }
    engine.setSnapshot({ candidatePipVisible: true, micPipActive: true });
  }

  /* ════════════════════════════════════════════════════════════════════
     SETUP SCREEN MICROPHONE  (test mic before interview starts)
     ════════════════════════════════════════════════════════════════════ */
  async function toggleSetupMic() {
    if (!engine.micOn) {
      engine.setSnapshot({
        setupMicBtnText: 'Checking Microphone…',
        setupMicBtnDisabled: true,
      });

      engine.clearSetupDeviceError('microphone');

      const result = await checkMediaDeviceAvailability('microphone');

      engine.setSnapshot({
        setupMicBtnDisabled: false,
      });

      if (result.ok) {
        engine.setupMicStream = result.stream;
        engine.micOn = true;
        engine.setSnapshot({
          micOn: true,
          setupMicBtnActive: true,
          setupMicBtnText: 'Disable Microphone',
          setupMicIndicatorActive: true,
        });
        engine.clearSetupDeviceError('microphone');
        console.log('[Mic] Pre-enabled in setup');
      } else {
        engine.micOn = false;
        engine.setSnapshot({
          micOn: false,
          setupMicBtnActive: false,
          setupMicBtnText: 'Enable Microphone',
          setupMicIndicatorActive: false,
        });
        engine.showSetupDeviceError(
          'microphone',
          result.message,
          () => engine.toggleSetupMic(),
          'Retry Microphone'
        );
        console.warn('[Mic] Failed availability check:', result);
      }
    } else {
      _shutSetupMic();
      engine.clearSetupDeviceError('microphone');
    }
  }

  function _shutSetupMic() {
    if (engine.setupMicStream) { engine.setupMicStream.getTracks().forEach(t => t.stop()); engine.setupMicStream = null; }
    engine.micOn = false;
    engine.setSnapshot({
      micOn: false,
      setupMicBtnActive: false,
      setupMicBtnText: 'Enable Microphone',
      setupMicIndicatorActive: false,
    });
    console.log('[Mic] OFF (setup)');
  }

  return {
    _connectVadSocket, buildAudioPipeline,
    toggleSetupCamera, _shutCamera, _activatePIP,
    toggleSetupMic, _shutSetupMic,
  };
}