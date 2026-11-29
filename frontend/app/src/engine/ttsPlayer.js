/**
 * ttsPlayer.js — Audio-only Inworld TTS player with an optional Azure fallback.
 * Plays synthesized sentences strictly in FIFO order, pre-synthesizing the next
 * sentence in advance for low latency, and feeding both the local speakers
 * and a MediaStream destination for interview recording.
 */

const DEFAULT_AZURE_VOICE = 'en-US-JennyMultilingualNeural';

export class TtsPlayer {
  /**
   * @param {Object} options
   * @param {Object} [options.speechCfg] - Azure SpeechSDK SpeechConfig
   * @param {string} [options.voice] - TTS voice name (defaults to en-US-JennyMultilingualNeural)
   * @param {(text: string) => void} [options.onSentenceStart] - Fired when audio starts playing
   * @param {(text: string) => void} [options.onSentenceEnd] - Fired when sentence finishes playing or fails
   * @param {() => void} [options.onQueueEmpty] - Fired when the sentence queue is empty
   */
  constructor({
    speechCfg,
    provider,
    api,
    getSessionId,
    voice,
    onSentenceStart,
    onSentenceEnd,
    onQueueEmpty,
  } = {}) {
    this.speechCfg = speechCfg || null;
    this.provider = provider || 'inworld';
    this.api = api || null;
    this.getSessionId = getSessionId || (() => null);
    this.voice = voice || (this.provider === 'azure' ? DEFAULT_AZURE_VOICE : '');
    this.onSentenceStart = onSentenceStart || null;
    this.onSentenceEnd = onSentenceEnd || null;
    this.onQueueEmpty = onQueueEmpty || null;

    this.audioCtx = null;
    this.gainNode = null;
    this.mediaStreamDest = null;
    this.synthesizer = null;

    this._queue = [];
    this._isPlaying = false;
    this._currentSource = null;
    this._cancelId = 0;
  }

  /**
   * Create or resume the shared AudioContext in response to a user click.
   * Satisfies browser autoplay requirements.
   * @returns {Promise<void>}
   */
  async unlock() {
    this._ensureAudioGraph();
    if (this.audioCtx && this.audioCtx.state === 'suspended') {
      try {
        await this.audioCtx.resume();
      } catch (err) {
        console.warn('[TtsPlayer] Failed to resume AudioContext during unlock():', err);
      }
    }
  }

  /**
   * Lazily sets up the Web Audio API nodes:
   * Source -> GainNode -> audioCtx.destination (speakers)
   *                   -> mediaStreamDest (MediaStream destination for recording)
   */
  _ensureAudioGraph() {
    if (this.audioCtx) return;
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextClass) {
      console.warn('[TtsPlayer] Web Audio API is not supported in this environment.');
      return;
    }

    try {
      this.audioCtx = new AudioContextClass();
      this.gainNode = this.audioCtx.createGain();
      /* Play the AI voice slightly below unity so speakers don't blast audio
         that the mic can re-pick up as echo (which STT would treat as
         candidate speech during STATE === 'speaking' → false barge-in).
         STT push stream stays fully open; nothing is gated or muted. */
      this.gainNode.gain.value = 0.85;
      this.mediaStreamDest = this.audioCtx.createMediaStreamDestination();

      // Connect gain to speakers and to the MediaStream destination.
      // mediaStreamDest is NOT connected to audioCtx.destination, preventing double playback.
      this.gainNode.connect(this.audioCtx.destination);
      this.gainNode.connect(this.mediaStreamDest);
    } catch (err) {
      console.warn('[TtsPlayer] Failed to initialize AudioContext graph:', err);
    }
  }

  /**
   * Lazily initializes or returns the Azure SpeechSynthesizer.
   * Configures synthesis-specific properties safely without modifying STT recognition properties.
   */
  _getSynthesizer() {
    if (this.synthesizer) return this.synthesizer;

    const SpeechSDK = window.SpeechSDK;
    if (!SpeechSDK) {
      console.warn('[TtsPlayer] window.SpeechSDK is not loaded.');
      return null;
    }

    if (!this.speechCfg) {
      console.warn('[TtsPlayer] No speechCfg provided for SpeechSynthesizer.');
      return null;
    }

    try {
      // Set output format to RIFF 24kHz 16-bit mono PCM so audioData is standard WAV decodable by Web Audio
      if (SpeechSDK.SpeechSynthesisOutputFormat) {
        this.speechCfg.speechSynthesisOutputFormat =
          SpeechSDK.SpeechSynthesisOutputFormat.Riff24Khz16BitMonoPcm;
      }
      this.speechCfg.speechSynthesisVoiceName = this.voice;

      // audioConfig = null ensures Azure SDK does NOT play through system speakers directly
      this.synthesizer = new SpeechSDK.SpeechSynthesizer(this.speechCfg, null);
    } catch (err) {
      console.warn('[TtsPlayer] Failed to create SpeechSynthesizer:', err);
      this.synthesizer = null;
    }

    return this.synthesizer;
  }

  /**
   * Request raw synthesis audio bytes from the selected provider.
   * @param {string} text
   * @returns {Promise<ArrayBuffer>}
   */
  _synthesizeText(text) {
    if (this.provider === 'inworld') {
      if (!this.api || !this.getSessionId()) {
        return Promise.reject(new Error('Inworld TTS is not initialized.'));
      }
      return this.api.synthesizeTts(text, this.getSessionId(), this.voice);
    }

    return new Promise((resolve, reject) => {
      const synth = this._getSynthesizer();
      if (!synth) {
        reject(new Error('SpeechSynthesizer is unavailable.'));
        return;
      }

      synth.speakTextAsync(
        text,
        (result) => {
          const SpeechSDK = window.SpeechSDK;
          if (
            result &&
            SpeechSDK &&
            result.reason === SpeechSDK.ResultReason.SynthesizingAudioCompleted
          ) {
            resolve(result.audioData);
          } else {
            const errDetail = result
              ? result.errorDetails || result.reason
              : 'Unknown synthesis error';
            reject(new Error(`Azure TTS synthesis rejected: ${errDetail}`));
          }
        },
        (err) => {
          reject(err instanceof Error ? err : new Error(String(err)));
        }
      );
    });
  }

  /**
   * Synthesize text and decode into an AudioBuffer.
   * @param {string} text
   * @returns {Promise<AudioBuffer>}
   */
  async _synthesizeAndDecode(text) {
    const audioData = await this._synthesizeText(text);
    this._ensureAudioGraph();
    if (!this.audioCtx) {
      throw new Error('AudioContext unavailable for decoding.');
    }
    // Clone buffer slice to safeguard against detached buffers in decodeAudioData
    const bufferCopy = audioData.slice(0);
    return await this.audioCtx.decodeAudioData(bufferCopy);
  }

  /**
   * Synthesize and decode an item with 1 automatic retry on failure.
   * @param {Object} item
   * @returns {Promise<AudioBuffer|null>}
   */
  async _prepareItem(item) {
    if (item.prepPromise) return item.prepPromise;

    item.prepPromise = (async () => {
      // First attempt
      try {
        if (item.cancelId !== this._cancelId) return null;
        const buf = await this._synthesizeAndDecode(item.text);
        if (item.cancelId !== this._cancelId) return null;
        return buf;
      } catch (err1) {
        if (item.cancelId !== this._cancelId) return null;
        console.warn(
          `[TtsPlayer] Synthesis/decode attempt 1 failed for "${item.text}":`,
          err1,
          '— Retrying once…'
        );

        // Retry attempt
        try {
          if (item.cancelId !== this._cancelId) return null;
          const buf = await this._synthesizeAndDecode(item.text);
          if (item.cancelId !== this._cancelId) return null;
          return buf;
        } catch (err2) {
          if (item.cancelId !== this._cancelId) return null;
          console.warn(
            `[TtsPlayer] Synthesis/decode retry failed for "${item.text}":`,
            err2
          );
          return null;
        }
      }
    })();

    return item.prepPromise;
  }

  /**
   * Add one sentence to the playback queue.
   * @param {string} text
   * @param {(() => void)|null} [resolve] - Optional resolve function for speak() Promise
   */
  enqueue(text, resolve = null) {
    if (typeof text !== 'string') return;
    const trimmed = text.trim();
    if (!trimmed) {
      if (resolve) resolve();
      return;
    }

    const item = {
      text: trimmed,
      cancelId: this._cancelId,
      resolve,
      prepPromise: null,
    };

    this._queue.push(item);

    // If idle, start immediately
    if (!this._isPlaying) {
      this._prepareItem(item);
      this._playNext();
    } else if (this._queue.length === 1) {
      // If currently playing and this is the only pending item, pre-synthesize it
      this._prepareItem(item);
    }
  }

  /**
   * Enqueue a sentence and return a Promise that resolves when it finishes playing.
   * @param {string} text
   * @returns {Promise<void>}
   */
  speak(text) {
    return new Promise((resolve) => {
      this.enqueue(text, resolve);
    });
  }

  /**
   * Internal queue processor ensuring strict FIFO playback with lookahead.
   */
  async _playNext() {
    if (this._isPlaying) return;

    if (this._queue.length === 0) {
      if (typeof this.onQueueEmpty === 'function') {
        try {
          this.onQueueEmpty();
        } catch (cbErr) {
          console.warn('[TtsPlayer] onQueueEmpty error:', cbErr);
        }
      }
      return;
    }

    const currentCancelId = this._cancelId;
    const item = this._queue.shift();
    this._isPlaying = true;

    // Lookahead: Pre-synthesize next sentence while current is processing/playing
    if (this._queue.length > 0) {
      this._prepareItem(this._queue[0]);
    }

    let audioBuffer = null;
    try {
      audioBuffer = await this._prepareItem(item);
    } catch (err) {
      console.warn(`[TtsPlayer] Error preparing item "${item.text}":`, err);
    }

    // Abort if cancelled during synthesis
    if (currentCancelId !== this._cancelId) {
      this._isPlaying = false;
      return;
    }

    // If synthesis and retry both failed, still trigger onSentenceEnd so the engine never hangs
    if (!audioBuffer) {
      if (typeof this.onSentenceEnd === 'function') {
        try {
          this.onSentenceEnd(item.text);
        } catch (cbErr) {
          console.warn('[TtsPlayer] onSentenceEnd error:', cbErr);
        }
      }
      if (item.resolve) {
        item.resolve();
      }
      this._isPlaying = false;
      this._playNext();
      return;
    }

    // Ensure audio context is ready
    this._ensureAudioGraph();
    if (this.audioCtx && this.audioCtx.state === 'suspended') {
      try {
        await this.audioCtx.resume();
      } catch (err) {
        console.warn('[TtsPlayer] AudioContext resume failed before play:', err);
      }
    }

    if (currentCancelId !== this._cancelId) {
      this._isPlaying = false;
      return;
    }

    // Audio actually starts playing
    if (typeof this.onSentenceStart === 'function') {
      try {
        this.onSentenceStart(item.text);
      } catch (cbErr) {
        console.warn('[TtsPlayer] onSentenceStart error:', cbErr);
      }
    }

    // Play the decoded AudioBuffer through the Web Audio graph
    await new Promise((resolve) => {
      let sourceNode = null;
      let finished = false;

      const cleanup = () => {
        if (finished) return;
        finished = true;
        if (sourceNode) {
          try {
            sourceNode.disconnect();
          } catch {}
        }
        this._currentSource = null;
        resolve();
      };

      try {
        sourceNode = this.audioCtx.createBufferSource();
        sourceNode.buffer = audioBuffer;
        sourceNode.connect(this.gainNode);
        this._currentSource = sourceNode;

        sourceNode.onended = () => {
          cleanup();
        };

        sourceNode.start(0);

        // Lookahead: ensure the upcoming sentence is synthesizing while this plays
        if (this._queue.length > 0) {
          this._prepareItem(this._queue[0]);
        }
      } catch (playErr) {
        console.warn('[TtsPlayer] Audio playback initiation failed:', playErr);
        cleanup();
      }
    });

    // Abort callbacks if cancelled during playback
    if (currentCancelId !== this._cancelId) {
      this._isPlaying = false;
      return;
    }

    // Sentence playback completed naturally
    if (typeof this.onSentenceEnd === 'function') {
      try {
        this.onSentenceEnd(item.text);
      } catch (cbErr) {
        console.warn('[TtsPlayer] onSentenceEnd error:', cbErr);
      }
    }

    if (item.resolve) {
      item.resolve();
    }

    this._isPlaying = false;
    this._playNext();
  }

  /**
   * Stop current audio immediately, clear the queue, and suppress callbacks
   * for cancelled items. Safe to call at any time, even before unlock.
   */
  cancel() {
    this._cancelId++;
    const pendingItems = this._queue;
    this._queue = [];
    this._isPlaying = false;

    if (this._currentSource) {
      try {
        this._currentSource.onended = null;
        this._currentSource.stop(0);
        this._currentSource.disconnect();
      } catch {}
      this._currentSource = null;
    }

    // Resolve any pending speak() promises so awaiting callers do not hang
    for (const item of pendingItems) {
      if (item.resolve) {
        try {
          item.resolve();
        } catch {}
      }
    }
  }

  /**
   * Returns a MediaStream with the AI voice from the MediaStreamAudioDestinationNode
   * so the media recorder can capture it.
   * @returns {MediaStream|null}
   */
  getOutputStream() {
    this._ensureAudioGraph();
    return this.mediaStreamDest ? this.mediaStreamDest.stream : null;
  }

  /**
   * Close the synthesizer, disconnect audio nodes, and close the AudioContext.
   */
  dispose() {
    this.cancel();

    if (this.synthesizer) {
      try {
        this.synthesizer.close();
      } catch (err) {
        console.warn('[TtsPlayer] Error closing SpeechSynthesizer:', err);
      }
      this.synthesizer = null;
    }

    if (this.gainNode) {
      try {
        this.gainNode.disconnect();
      } catch {}
      this.gainNode = null;
    }

    if (this.mediaStreamDest) {
      try {
        this.mediaStreamDest.disconnect();
      } catch {}
      this.mediaStreamDest = null;
    }

    if (this.audioCtx && this.audioCtx.state !== 'closed') {
      try {
        this.audioCtx.close();
      } catch (err) {
        console.warn('[TtsPlayer] Error closing AudioContext:', err);
      }
      this.audioCtx = null;
    }
  }
}
