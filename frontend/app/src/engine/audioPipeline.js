import { io } from 'socket.io-client';
import { SILENCE_BUFFER } from './constants.js';

/**
 * audioPipeline.js — mic capture → AudioWorklet (PCM + VAD framing) → Azure
 * STT push-stream, plus the server-side Silero VAD socket, and the setup-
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
      if (engine.STATE !== 'listening') return;
      if (is_speech) {
        engine._lastEnergyMs = Date.now();
        engine._hadEnergyThisTurn = true;
        /* Silero is the fastest signal we have (32ms windows) — cancel the
           breath-pause grace timer the instant real speech resumes, don't
           wait for Azure to also finalize a new STT phrase. */
        engine._cancelTurnGrace('renewed speech (Silero VAD)');
      }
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

    // vite.config.js sets base: '/static/dist/' so the build matches where Flask
    // serves it from — a hardcoded '/vad-processor.js' 404s in both dev and prod.
    await engine.audioCtx.audioWorklet.addModule(`${import.meta.env.BASE_URL}vad-processor.js`);
    const worklet = new AudioWorkletNode(engine.audioCtx, 'vad-processor');
    src.connect(hp); hp.connect(comp); comp.connect(worklet);

    engine.pushStream = window.SpeechSDK.AudioInputStream.createPushStream(
      window.SpeechSDK.AudioStreamFormat.getWaveFormatPCM(48000, 16, 1)
    );
    worklet.port.onmessage = ({ data }) => {
      /* ── PCM: forward to Azure STT push-stream ── */
      if (data.type === 'pcm') {
        if (engine.STATE === 'listening' || engine.STATE === 'speaking') {
          engine.pushStream.write(data.buffer.buffer);
        } else if (engine.STATE === 'thinking') {
          engine.pushStream.write(SILENCE_BUFFER);
        }
        return;
      }

      /* ── VAD: forward downsampled frame to server-side Silero ── */
      if (data.type === 'vad_chunk' && engine.STATE === 'listening' && engine._vadConnected) {
        engine._vadSocket.emit('audio_chunk', data.buffer.buffer);
      }
    };
    console.log('[Audio] Pipeline ready');
  }

  /* ════════════════════════════════════════════════════════════════════
     SETUP SCREEN CAMERA  (starts before interview)
     ════════════════════════════════════════════════════════════════════ */
  async function _startCamera() {
    return navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' },
      audio: false
    });
  }

  async function toggleSetupCamera() {
    if (!engine.camOn) {
      try {
        try {
          engine.camStream = await _startCamera();
        } catch (err) {
          /* "Timeout starting video source" is frequently a transient
             driver hiccup (esp. on Windows) rather than a real permission
             or hardware conflict — one quick retry clears it most of the time. */
          if (err.name === 'NotReadableError' || /timeout/i.test(err.message || '')) {
            console.warn('[Camera] First attempt failed, retrying once:', err);
            await new Promise(r => setTimeout(r, 600));
            engine.camStream = await _startCamera();
          } else {
            throw err;
          }
        }
        const setupVid = engine.refs.setupCamVideo?.current;
        if (setupVid) {
          setupVid.srcObject = engine.camStream;
          /* getUserMedia resolves after an await, so the browser can silently
             block the implicit autoplay from the `autoPlay` attribute — call
             play() explicitly or the preview stays paused on a blank frame. */
          setupVid.play().catch(() => {});
        }
        engine.camOn = true;
        engine.setSnapshot({ camOn: true, setupCamBtnActive: true });
        engine._lockdownRequestNotifyPermission();
        console.log('[Camera] ON (setup screen)');
      } catch (err) {
        alert(
          'Cannot access camera:\n' + err.message +
          '\n\nThis usually means another app or browser tab is already using the camera, ' +
          'or it is blocked in Windows Settings > Privacy & security > Camera. ' +
          'Close other apps using the camera and try again.'
        );
        console.warn('[Camera] Error:', err);
      }
    } else {
      _shutCamera();
    }
  }

  function _shutCamera() {
    if (engine.camStream) { engine.camStream.getTracks().forEach(t => t.stop()); engine.camStream = null; }
    const setupVid = engine.refs.setupCamVideo?.current;
    if (setupVid) setupVid.srcObject = null;
    const camVid = engine.refs.camVideo?.current;
    if (camVid) camVid.srcObject = null;

    engine.camOn = false;
    engine.setSnapshot({ camOn: false, setupCamBtnActive: false, candidatePipVisible: false, micPipActive: false });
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
      try {
        engine.setupMicStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
        engine.micOn = true;
        engine.setSnapshot({ micOn: true, setupMicBtnActive: true, setupMicIndicatorActive: true });
        engine._lockdownRequestNotifyPermission();
        console.log('[Mic] Pre-enabled in setup');
      } catch (err) {
        alert('Cannot access microphone:\n' + err.message + '\nPlease allow microphone access in your browser.');
        console.warn('[Mic] Error:', err);
      }
    } else {
      _shutSetupMic();
    }
  }

  function _shutSetupMic() {
    if (engine.setupMicStream) { engine.setupMicStream.getTracks().forEach(t => t.stop()); engine.setupMicStream = null; }
    engine.micOn = false;
    engine.setSnapshot({ micOn: false, setupMicBtnActive: false, setupMicIndicatorActive: false });
    console.log('[Mic] OFF (setup)');
  }

  return {
    _connectVadSocket, buildAudioPipeline,
    toggleSetupCamera, _shutCamera, _activatePIP,
    toggleSetupMic, _shutSetupMic,
  };
}