/**
 * avatarSession.js — Azure Avatar WebRTC connection + TTS + subtitle ticking.
 * Ported from interview.js `setupAvatar()` / `speakText()` / `updateSubtitles()`.
 */
export function attachAvatarSession(engine) {
  // Azure TTS Avatar SDK requires character-specific style name formats.
  // Lisa's valid styles are "graceful-sitting" and "casual-sitting" — the "-sitting"
  // suffix is mandatory. Cosmos DB may store the shorthand ("graceful", "casual"),
  // so we normalise here before passing to the SDK. Other avatars are unaffected.
  function resolveAvatarStyle(character, style) {
    if (character.toLowerCase() === 'lisa') {
      return 'casual-sitting'; // Lisa only supports casual-sitting
    }
    return style;
  }

  async function setupAvatar() {
    const SpeechSDK = window.SpeechSDK;
    for (let i = 0; i < 100; i++) {
      if (typeof window.SpeechSDK !== 'undefined') break;
      await new Promise(r => setTimeout(r, 100));
    }
    if (typeof window.SpeechSDK === 'undefined')
      throw new Error('Azure Speech SDK did not load. Disable ad-blocker and refresh.');

    engine.showOverlay('Registering session…');
    engine.clientId = (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2));
    // Pass candidate-specific avatar config (set from Cosmos DB by startInterview)
    // so the server-side client record also reflects the correct character/style/voice.
    const cfgR = await engine.api.connectAvatar({
      client_id: engine.clientId,
      avatar_character: engine.cfg.avatarCharacter,
      avatar_style: engine.cfg.avatarStyle,
      tts_voice: engine.cfg.ttsVoice,
    });
    if (cfgR.error) throw new Error('connectAvatar failed: ' + cfgR.error);

    engine.showOverlay('Fetching speech token…');
    // The prefetched token was fetched at page load — if the candidate lingered
    // on the setup screen past its ~9-10 min lifetime, reusing it here would
    // open the avatar's WebSocket with an already-expired Bearer token (401).
    const cached = engine._prefetchedToken;
    const cachedIsFresh = cached && !cached.error && cached.expiresAt && (cached.expiresAt - Date.now() > 30000);
    const tok = cachedIsFresh ? cached : await engine.api.getSpeechToken(true);
    engine._prefetchedToken = null;
    if (tok.error) throw new Error(tok.error);

    engine.showOverlay('Fetching ICE token…');
    const ice = await engine.api.getIceToken();
    if (ice.error) throw new Error(ice.error);

    engine.speechCfg = window.SpeechSDK.SpeechConfig.fromAuthorizationToken(tok.token, engine.cfg.speechRegion);
    engine.speechCfg.speechSynthesisVoiceName = engine.cfg.ttsVoice;
    engine.speechCfg.speechRecognitionLanguage = 'en-US';  /* eliminates language auto-detection latency */

    engine.showOverlay('Creating WebRTC connection…');
    const iceUrls = ice.Urls || ice.urls || [];
    const iceUser = ice.Username || ice.username || '';
    const icePass = ice.Password || ice.password || '';

    const pc = new RTCPeerConnection({
      iceServers: [{ urls: iceUrls, username: iceUser, credential: icePass }]
    });
    engine.avatarPC = pc;  /* save reference so mediaRecorderModule can tap avatar audio/video */
    pc.addTransceiver('video', { direction: 'sendrecv' });
    pc.addTransceiver('audio', { direction: 'sendrecv' });
    pc.oniceconnectionstatechange = () => console.log('[ICE]', pc.iceConnectionState);
    pc.onconnectionstatechange = () => console.log('[PC]', pc.connectionState);

    const videoEl = engine.refs.avatarVideo?.current;

    // Fallback: hide placeholder as soon as the <video> element actually starts playing.
    // This covers edge cases where ontrack fires but the kind-check timing is missed
    // (observed with Lisa and other Azure avatar characters that stream video slightly later).
    videoEl.addEventListener('playing', () => {
      engine.setSnapshot({ avatarVideoVisible: true });
      console.log('[Avatar] Video playing (fallback trigger)');
    }, { once: true });

    pc.ontrack = evt => {
      if (!videoEl.srcObject) videoEl.srcObject = new MediaStream();
      videoEl.srcObject.addTrack(evt.track);
      if (evt.track.kind === 'video') {
        engine.setSnapshot({ avatarVideoVisible: true });
        console.log('[Avatar] Video track live');
      }
    };

    const resolvedStyle = resolveAvatarStyle(engine.cfg.avatarCharacter, engine.cfg.avatarStyle);
    console.log('[Avatar] Resolved style:', engine.cfg.avatarCharacter, '→', resolvedStyle);
    const avatarCfg = new window.SpeechSDK.AvatarConfig(engine.cfg.avatarCharacter, resolvedStyle);
    avatarCfg.backgroundColor = '#e8eceeff'; /* solid white background */

    engine.avatarSynth = new window.SpeechSDK.AvatarSynthesizer(engine.speechCfg, avatarCfg);
    engine.avatarSynth.avatarEventReceived = (_s, e) => {
      const ev = e.description;
      console.log('[AvatarEvent]', ev);
      if (ev === 'TurnStart') {
        engine.STATE = 'speaking';
        engine._aiSpeechStartMs = Date.now();
        engine.showMicPill('speaking');
        engine.setStatus('Avatar speaking…', 'active');
        /* Streaming mode: show subtitle from queue */
        if (engine._isStreamingMode && engine._speechQueue.length > 0) {
          engine.setSnapshot({ subtitleText: engine._speechQueue[0] });
        }
      }
      if (ev === 'TurnEnd') {
        engine.stopWordTicker();
        engine.currentWordIdx = 0;
        engine.setSnapshot({ subtitleText: '' });

        /* Streaming mode: pop finished sentence from queue */
        if (engine._isStreamingMode) {
          if (engine._speechQueue.length > 0) engine._speechQueue.shift();
          engine._speechPending = Math.max(0, engine._speechPending - 1);
        }

        /* Legacy speakText promise (used for greeting) */
        if (engine._avatarSpeechResolve) {
          const _res = engine._avatarSpeechResolve;
          engine._avatarSpeechResolve = null;
          _res();
          if (engine.STATE === 'done' || engine._finishCalled) return;
        }

        if (engine.STATE === 'speaking') {
          if (engine._isStreamingMode) {
            /* Wait until ALL sentences are done AND stream has ended */
            if (engine._streamComplete && engine._speechPending <= 0) {
              engine._isStreamingMode = false;
              if (engine._interviewEndedFlag && !engine._finishCalled) {
                engine.finishInterview();
              } else {
                engine.wasInterrupt = false;
                engine.goListening(true);
              }
            }
            /* Otherwise more sentences are queued — avatar auto-plays next */
          } else {
            /* Legacy mode (single speakText) */
            engine.wasInterrupt = false;
            engine.goListening(true);
          }
        }
      }
    };

    engine.showOverlay('Starting avatar… (up to 15 s)');
    try { await engine.avatarSynth.startAvatarAsync(pc); }
    catch (err) { throw new Error('Avatar start failed: ' + err); }
    console.log('[Avatar] Connected and ready');
  }

  function stopWordTicker() { clearInterval(engine.wordTicker); engine.wordTicker = null; }

  function updateSubtitles() {
    /* Clear subtitles when avatar is not speaking */
    if (engine.STATE !== 'speaking') {
      engine.setSnapshot({ subtitleText: '' });
      return;
    }

    /* Find which sentence the current word index falls inside */
    const activeSent = engine.currentSubtitleSentences.find(
      s => engine.currentWordIdx >= s.startWord && engine.currentWordIdx < s.endWord
    ) || null;

    if (activeSent) {
      if (engine.snapshot.subtitleText !== activeSent.text) {
        engine.setSnapshot({ subtitleText: activeSent.text });
      }
    } else {
      engine.setSnapshot({ subtitleText: '' });
    }
  }

  async function speakText(text) {
    if (!engine.avatarSynth || !text) return;
    try { await engine.avatarSynth.stopSpeakingAsync(); } catch (_) { }

    /* Split the full text into sentences */
    const sents = text.match(/.*?[.!?]+(?:\s|$)|.+/g)
      ?.map(s => s.trim()).filter(s => s.length > 0) || [text];

    /* Compute cumulative word offsets for each sentence */
    engine.currentSubtitleSentences = [];
    let wCount = 0;
    for (let s of sents) {
      const wc = s.trim().split(/\s+/).length;
      engine.currentSubtitleSentences.push({
        text: s,
        startWord: wCount,
        endWord: wCount + wc       /* exclusive — subtitle clears at this boundary */
      });
      wCount += wc;
    }

    /* Reset state */
    engine.setSnapshot({ subtitleText: '' });
    engine.currentWordIdx = 0;
    engine.stopWordTicker();

    /* Tick word index ~every 380 ms while avatar is speaking */
    engine.wordTicker = setInterval(() => {
      if (engine.STATE === 'speaking') {
        engine.currentWordIdx++;
        engine.updateSubtitles();
      }
    }, 320);  /* tuned for lower latency */

    /*
     * speakTextAsync callback fires when Azure ACCEPTS the TTS request,
     * NOT when the avatar finishes speaking. We resolve on TurnEnd instead
     * (via _avatarSpeechResolve) so that:
     *   await speakText(farewell)   ← truly waits until avatar goes silent
     * A 30 s safety timeout prevents hanging if TurnEnd never fires.
     */
    return new Promise(resolve => {
      const _timeout = setTimeout(() => {
        engine._avatarSpeechResolve = null;
        console.warn('[speakText] TurnEnd timeout — resolving anyway');
        resolve();
      }, 30000);

      engine._avatarSpeechResolve = () => {
        clearTimeout(_timeout);
        resolve();
      };

      engine.avatarSynth.speakTextAsync(
        text,
        () => { /* TTS accepted — TurnEnd will resolve the promise */ },
        er => {
          console.error('[TTS]', er);
          clearTimeout(_timeout);
          engine._avatarSpeechResolve = null;
          resolve();
        }
      );
    });
  }

  return { setupAvatar, speakText, updateSubtitles, stopWordTicker };
}
