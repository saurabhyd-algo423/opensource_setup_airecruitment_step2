/**
 * vad-processor.js  —  AudioWorkletProcessor
 *
 * Two responsibilities:
 *   1. Convert raw microphone Float32 samples → Int16 PCM frames
 *      and post them to the main thread for the Azure STT push-stream.
 *      (UNCHANGED from before — Azure STT path is unaffected.)
 *
 *   2. Downsample the same input to 16 kHz and accumulate fixed
 *      512-sample (32 ms) windows, posting them to the main thread as
 *      `vad_chunk` frames. The main thread forwards these to the
 *      server-side Silero VAD over a WebSocket — speech/silence
 *      decisions no longer happen locally via RMS energy.
 *
 * Frame size (PCM / Azure):  20 ms @ 48 kHz = 960 samples per post.
 * Frame size (VAD / Silero): 32 ms @ 16 kHz = 512 samples per post.
 */

const SAMPLE_RATE   = 48000;
const FRAME_MS      = 20;
const FRAME_SAMPLES = (SAMPLE_RATE * FRAME_MS) / 1000;  // 960

const VAD_SAMPLE_RATE = 16000;
const VAD_WINDOW      = 512;                              // Silero's required window size @16kHz
const RESAMPLE_RATIO  = SAMPLE_RATE / VAD_SAMPLE_RATE;     // 3.0

class PcmPassthroughProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    /* PCM (Azure) state — unchanged */
    this._buf = new Float32Array(FRAME_SAMPLES);
    this._pos = 0;

    /* Downsample (VAD) state */
    this._resampleAccum = [];   // leftover 48kHz samples not yet consumed by resampler
    this._vadFrame      = [];   // accumulating 16kHz samples until we hit VAD_WINDOW
  }

  /* Simple linear-interpolation downsample 48kHz → 16kHz.
     Adequate for VAD purposes (not used for transcription). */
  _downsample(inputSamples) {
    const combined = this._resampleAccum.concat(Array.from(inputSamples));
    const outLen = Math.floor(combined.length / RESAMPLE_RATIO);
    const out = new Float32Array(outLen);
    for (let i = 0; i < outLen; i++) {
      const srcIdx = i * RESAMPLE_RATIO;
      const i0 = Math.floor(srcIdx);
      const i1 = Math.min(i0 + 1, combined.length - 1);
      const frac = srcIdx - i0;
      out[i] = combined[i0] * (1 - frac) + combined[i1] * frac;
    }
    const consumed = outLen * RESAMPLE_RATIO;
    this._resampleAccum = combined.slice(Math.floor(consumed));
    return out;
  }

  _floatToInt16(float32) {
    const int16 = new Int16Array(float32.length);
    for (let i = 0; i < float32.length; i++) {
      int16[i] = Math.max(-32768, Math.min(32767, Math.round(float32[i] * 32767)));
    }
    return int16;
  }

  process(inputs) {
    const ch = (inputs[0] || [])[0];
    if (!ch) return true;

    /* ── 1. PCM frame → main thread (for Azure STT) — unchanged ── */
    for (let i = 0; i < ch.length; i++) {
      this._buf[this._pos++] = ch[i];
      if (this._pos >= FRAME_SAMPLES) {
        const pcm = new Int16Array(FRAME_SAMPLES);
        for (let j = 0; j < FRAME_SAMPLES; j++) {
          pcm[j] = Math.max(-32768, Math.min(32767, Math.round(this._buf[j] * 32767)));
        }
        this.port.postMessage({ type: 'pcm', buffer: pcm }, [pcm.buffer]);
        this._pos = 0;
      }
    }

    /* ── 2. Downsample to 16kHz → fixed 512-sample VAD windows ── */
    const down = this._downsample(ch);
    for (let i = 0; i < down.length; i++) this._vadFrame.push(down[i]);
    while (this._vadFrame.length >= VAD_WINDOW) {
      const frameSamples = this._vadFrame.splice(0, VAD_WINDOW);
      const vadPcm = this._floatToInt16(Float32Array.from(frameSamples));
      this.port.postMessage({ type: 'vad_chunk', buffer: vadPcm }, [vadPcm.buffer]);
    }

    return true;
  }
}

registerProcessor('vad-processor', PcmPassthroughProcessor);
