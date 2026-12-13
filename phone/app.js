/**
 * JARVIS Phone App — Main Controller (V0.4.0 MARK III PRO)
 *
 * Upgrades:
 *  - Tactical Tab Navigation (HUD Vocal, Télécommande PC, Console & Logs)
 *  - Web Speech API TTS Engine (polite French vocal response from JARVIS)
 *  - Dynamic Stark Arc Reactor with multi-ring counter-rotation
 *  - 16-bar animated audio spectrum visualizer
 *  - Tactile Volume Controller with custom range slider & quick presets
 *  - Real-time HUD Directive feedback display
 *  - Interactive Action History with one-tap Re-run
 *  - Pure Web Audio API synthesized Sci-Fi Sound FX (zero asset files)
 *  - Robust iOS Safari continuous Hands-Free Speech Engine with wake-word gating
 */

'use strict';

/* =========================================================================
   CONFIG
   ========================================================================= */
const CONFIG = (() => {
  const proto = window.location.protocol;
  const host  = window.location.hostname;
  const port  = window.location.port;

  return {
    AGENT_URL: `${proto}//${host}:${port || (proto === 'https:' ? '8443' : '8000')}`,
    IS_SECURE: proto === 'https:' || host === 'localhost' || host === '127.0.0.1',

    SPEECH_LANG:          'fr-FR',
    MIN_TRANSCRIPT_LEN:   2,
    HEALTH_INTERVAL:      6000,
  };
})();

/* =========================================================================
   STATE
   ========================================================================= */
const State = {
  phase:           'idle',       // idle | standby | listening | processing | executing | success | error
  activeTab:       'hud',        // hud | remote | console
  connection:      'connecting', // connecting | connected | error
  isListening:     false,
  continuousMode:  localStorage.getItem('jarvis_continuous_mode') === 'true',
  ttsEnabled:      localStorage.getItem('jarvis_tts_enabled') !== 'false',
  soundEnabled:    localStorage.getItem('jarvis_sound_enabled') !== 'false',
  speechSupported: false,
  latencyMs:       null,
  currentVolume:   50,
};

/* =========================================================================
   WAKE WORD DETECTOR ("Jarvis", "Hey Jarvis", etc.)
   ========================================================================= */
const WakeWord = (() => {
  // Matches "jarvis", "jarvisse", "javis" optionally preceded by "hey", "dis", "ok", "salut", "eh"
  const WAKE_REGEX = /(?:^|\b)(?:hey|eh|dis|ok|salut)?\s*(?:jarvis|jarvisse|javis)\b/i;

  function hasWakeWord(text) {
    if (!text || typeof text !== 'string') return false;
    return WAKE_REGEX.test(text);
  }

  function extractCommand(text) {
    if (!text || typeof text !== 'string') return '';
    const match = text.match(WAKE_REGEX);
    if (!match) return text.trim();

    const endIdx = match.index + match[0].length;
    let remainder = text.slice(endIdx).trim();
    // Clean up leading punctuation and filler words
    remainder = remainder.replace(/^[,.\-;:!?\s]+/, '').trim();
    return remainder;
  }

  return { hasWakeWord, extractCommand };
})();

/* =========================================================================
   VOICE ACTIVITY DETECTOR (VAD — AudioContext + AnalyserNode + AEC)
   ========================================================================= */
const VoiceActivityDetector = (() => {
  let audioCtx = null;
  let mediaStream = null;
  let analyser = null;
  let source = null;
  let biquad = null;
  let animId = null;
  let isRunning = false;
  let onSpeechStartCb = null;
  let onSpeechEndCb = null;

  let speechFrames = 0;
  let silenceFrames = 0;
  let isSpeakingDetected = false;

  let energyThreshold = 0.045; // RMS threshold (0.0 to 1.0)
  const MIN_SPEECH_FRAMES = 3;  // ~50ms of sustained voice
  const HANGOVER_FRAMES = 15;   // ~250ms of silence before speech end

  async function start() {
    if (isRunning) return;
    try {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        return;
      }

      mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      audioCtx = new AudioCtx();
      if (audioCtx.state === 'suspended') {
        await audioCtx.resume();
      }

      source = audioCtx.createMediaStreamSource(mediaStream);

      // Bandpass filter to isolate human vocal range (300Hz to 3400Hz)
      biquad = audioCtx.createBiquadFilter();
      biquad.type = 'bandpass';
      biquad.frequency.value = 1850;
      biquad.Q.value = 0.8;

      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 512;
      analyser.smoothingTimeConstant = 0.3;

      source.connect(biquad);
      biquad.connect(analyser);

      isRunning = true;
      _loop();
      console.log('[VAD] VoiceActivityDetector running with hardware AEC ✓');
    } catch (err) {
      console.warn('[VAD] getUserMedia / AudioContext not available:', err.name, err.message);
      isRunning = false;
    }
  }

  function _loop() {
    if (!isRunning || !analyser) return;

    const data = new Float32Array(analyser.fftSize);
    analyser.getFloatTimeDomainData(data);

    let sumSq = 0;
    for (let i = 0; i < data.length; i++) {
      sumSq += data[i] * data[i];
    }
    const rms = Math.sqrt(sumSq / data.length);

    if (rms > energyThreshold) {
      speechFrames++;
      silenceFrames = 0;
      if (speechFrames >= MIN_SPEECH_FRAMES && !isSpeakingDetected) {
        isSpeakingDetected = true;
        if (onSpeechStartCb) onSpeechStartCb(rms);
      }
    } else {
      silenceFrames++;
      if (silenceFrames >= HANGOVER_FRAMES) {
        speechFrames = 0;
        if (isSpeakingDetected) {
          isSpeakingDetected = false;
          if (onSpeechEndCb) onSpeechEndCb();
        }
      }
    }

    animId = requestAnimationFrame(_loop);
  }

  function stop() {
    isRunning = false;
    if (animId) cancelAnimationFrame(animId);
    if (source) { try { source.disconnect(); } catch {} }
    if (biquad) { try { biquad.disconnect(); } catch {} }
    if (mediaStream) {
      mediaStream.getTracks().forEach(t => t.stop());
      mediaStream = null;
    }
    if (audioCtx) {
      try { audioCtx.close(); } catch {}
      audioCtx = null;
    }
    isSpeakingDetected = false;
    speechFrames = 0;
    silenceFrames = 0;
  }

  function onSpeechStart(cb) { onSpeechStartCb = cb; }
  function onSpeechEnd(cb) { onSpeechEndCb = cb; }
  function setThreshold(val) { energyThreshold = val; }

  return {
    start,
    stop,
    onSpeechStart,
    onSpeechEnd,
    setThreshold,
    get isRunning() { return isRunning; },
    get isSpeakingDetected() { return isSpeakingDetected; },
  };
})();

/* =========================================================================
   ANTI-SELF-VOICE FILTERING (Echo vs User Speech Discriminator)
   ========================================================================= */
function isSelfVoiceEcho(transcript, ttsText) {
  if (!transcript) return false;
  if (!ttsText) return false;

  const norm = (s) => (s || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9\s]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

  const ttsNorm = norm(ttsText);
  const heardNorm = norm(transcript);
  if (!heardNorm) return false;

  // Interruption keywords always indicate user barge-in (never self-voice)
  const INTERRUPT_KEYWORDS = [
    'attends', 'attend', 'stop', 'arrete', 'arretes', 'arrête', 'non', 'pause',
    'chut', 'tais toi', 'tais-toi', 'pardon', 'minute', 'coupe', 'silence',
    'wait', 'oups', 'annule', 'annuler', 'quitte', 'ferme', 'recommence', 'ecoute'
  ];
  const heardWords = heardNorm.split(' ');
  for (const w of heardWords) {
    if (INTERRUPT_KEYWORDS.includes(w)) {
      return false; // Definitely user interruption!
    }
  }

  // If heard speech is an exact substring of what JARVIS is saying:
  if (ttsNorm.includes(heardNorm)) {
    return true; // Echo from speaker
  }

  // Check word overlap ratio
  const ttsWords = new Set(ttsNorm.split(' ').filter(w => w.length > 2));
  let matchCount = 0;
  let testCount = 0;
  for (const w of heardWords) {
    if (w.length > 2) {
      testCount++;
      if (ttsWords.has(w)) matchCount++;
    }
  }
  if (testCount > 0 && (matchCount / testCount) >= 0.75) {
    return true; // Echo from speaker
  }

  return false;
}

/* =========================================================================
   TTS ENGINE V0.4.3 — Natural Voice Interruption / Barge-In + Audio Queue
   =========================================================================

   States:
     IDLE            — No audio pending or playing
     LISTENING       — Actively listening for user input
     THINKING        — AI planning / generating response
     PREPARING_AUDIO — Audio received, initializing playback
     SPEAKING        — Audio playing out loud (barge-in monitoring active)
     INTERRUPTED     — User interrupted JARVIS, audio stopped immediately
     ERROR           — Audio or communication error
     FINISHED        — Playback completed normally
     PLAYBACK_BLOCKED — Safari refused autoplay
     PLAYBACK_ERROR  — Playback failure
   ========================================================================= */
const TTSEngine = (() => {
  // ── State ──────────────────────────────────────────────────────────────────
  const STATES = Object.freeze({
    IDLE:             'IDLE',
    LISTENING:        'LISTENING',
    THINKING:         'THINKING',
    PREPARING_AUDIO:  'PREPARING_AUDIO',
    SPEAKING:         'SPEAKING',
    INTERRUPTED:      'INTERRUPTED',
    ERROR:            'ERROR',
    FINISHED:         'FINISHED',
    PLAYBACK_BLOCKED: 'PLAYBACK_BLOCKED',
    PLAYBACK_ERROR:   'PLAYBACK_ERROR',
  });

  let audioState = STATES.IDLE;
  let audioPlayer = null;
  let isAudioUnlocked = false;       // True only after 'playing' confirmed on silent primer
  let frenchVoice = null;            // Web Speech fallback voice

  // Queue: array of { id, text, audioBase64 | null }
  const queue = [];
  let isProcessingQueue = false;
  let lastItem = null;               // Last played item for replay
  let currentResponseId = 0;         // Request / generation ID for stale cancellation
  let activeResponseId = 0;
  let currentTtsText = '';           // Current text being spoken
  let ttsStartTime = 0;              // Timestamp of when speech actually started

  // DOM refs (resolved lazily)
  let elStateBadge  = null;
  let elPlayBlocked = null;
  let elReplay      = null;

  function _resolveElements() {
    if (!elStateBadge)  elStateBadge  = document.getElementById('audio-state-badge');
    if (!elPlayBlocked) elPlayBlocked = document.getElementById('btn-play-blocked');
    if (!elReplay)      elReplay      = document.getElementById('btn-replay-audio');
  }

  // ── State management ───────────────────────────────────────────────────────
  function _setState(newState) {
    audioState = newState;
    _resolveElements();

    const BADGES = {
      [STATES.PREPARING_AUDIO]:  { text: '⟳ Préparation audio…', cls: 'audio-preparing' },
      [STATES.SPEAKING]:         { text: '🔊 JARVIS PARLE',       cls: 'audio-playing'   },
      [STATES.INTERRUPTED]:      { text: '⚡ Interrompu',         cls: 'audio-interrupted' },
      [STATES.LISTENING]:        { text: '🎙 J’écoute…',          cls: 'audio-listening' },
      [STATES.PLAYBACK_BLOCKED]: { text: '',                       cls: ''                },
      [STATES.PLAYBACK_ERROR]:   { text: '⚠ Erreur audio',        cls: 'audio-error'     },
      [STATES.ERROR]:            { text: '⚠ Erreur',              cls: 'audio-error'     },
      [STATES.FINISHED]:         { text: '✓ Réponse terminée',    cls: 'audio-finished'  },
      [STATES.IDLE]:             { text: '',                       cls: ''                },
    };

    const badge = BADGES[newState];

    if (elStateBadge) {
      if (badge && badge.text) {
        elStateBadge.textContent = badge.text;
        elStateBadge.className = `audio-state-badge ${badge.cls}`;
        elStateBadge.hidden = false;
      } else {
        elStateBadge.hidden = true;
      }
    }

    // Fallback "tap to play" button
    if (elPlayBlocked) {
      elPlayBlocked.hidden = (newState !== STATES.PLAYBACK_BLOCKED);
    }

    // Replay button: show only after FINISHED or BLOCKED
    if (elReplay) {
      elReplay.hidden = !(newState === STATES.FINISHED || newState === STATES.PLAYBACK_BLOCKED);
    }
  }

  // ── Audio player setup ────────────────────────────────────────────────────
  function _initAudioPlayer() {
    if (audioPlayer) return;

    audioPlayer = document.getElementById('jarvis-voice-player') || (() => {
      const a = document.createElement('audio');
      a.id = 'jarvis-voice-player';
      a.setAttribute('playsinline', '');
      document.body.appendChild(a);
      return a;
    })();

    audioPlayer.preload = 'auto';

    // 'playing' — audio actually started (confirmed, not just pending)
    audioPlayer.addEventListener('playing', () => {
      if (activeResponseId !== currentResponseId) {
        // Obsolete response (interrupted before playing)
        try { audioPlayer.pause(); audioPlayer.src = ''; } catch {}
        return;
      }
      ttsStartTime = performance.now();
      _setState(STATES.SPEAKING);
      if (window.UI) window.UI.setVocalState('SPEAKING');

      // Keep speech recognition listening for barge-in!
      if (window.SpeechEngine && !State.isListening) {
        window.SpeechEngine.start();
      }
      // Start VAD
      VoiceActivityDetector.start();
    });

    audioPlayer.addEventListener('ended', () => {
      if (activeResponseId !== currentResponseId) return; // Stale

      _setState(STATES.FINISHED);
      isProcessingQueue = false;
      VoiceActivityDetector.stop();
      _onPlaybackComplete();
      _processQueue();           // Play next item if any
    });

    audioPlayer.addEventListener('error', (ev) => {
      if (activeResponseId !== currentResponseId) return; // Stale

      const code = ev.target?.error?.code;
      console.warn('[TTS] Audio error code:', code, ev);
      _setState(STATES.PLAYBACK_ERROR);
      isProcessingQueue = false;
      VoiceActivityDetector.stop();
      _onPlaybackComplete();
      _processQueue();
    });
  }

  // ── Audio unlock on first user gesture ────────────────────────────────────
  function unlockAudio() {
    if (isAudioUnlocked) return;
    _initAudioPlayer();

    // Play a tiny, truly silent MP3 (44 bytes, 1 sample at 8kHz, 1-bit)
    const SILENT_MP3 = 'data:audio/mpeg;base64,SUQzBAAAAAABEVRYWFgAAAAtAAADY29tbWVudABCaWdTb3VuZEJhbmsgU291bmQgRWZmZWN0cyBMaWJyYXJ5//uQwAAAAAAAAAAAAAAAAAAAAAAASW5mbwAAAA8AAAACAAACcQCAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgIC//////////////////////////////////////////////////////////////////8AAAA5TFAMAAAA//uSwAACJQJvAAAAACJQBvAAAAIAAAA2SZkFaggCAgICAQEBAQEB//uSwDIAJQJvAAAAACJQBvAAAAIAAAA2SZkFaggCAgICAQEBAQEB';

    audioPlayer.src = SILENT_MP3;
    audioPlayer.volume = 0;

    const playPromise = audioPlayer.play();
    if (playPromise !== undefined) {
      playPromise
        .then(() => {
          const confirmPlaying = () => {
            isAudioUnlocked = true;
            audioPlayer.volume = 1;
            audioPlayer.removeEventListener('playing', confirmPlaying);
            console.log('[TTS] Audio context unlocked for iOS Safari ✓');
          };
          audioPlayer.addEventListener('playing', confirmPlaying, { once: true });
          setTimeout(() => {
            if (!isAudioUnlocked) {
              isAudioUnlocked = true;
              audioPlayer.volume = 1;
              console.log('[TTS] Audio unlock assumed (playing event timed out).');
            }
          }, 2000);
        })
        .catch((err) => {
          console.warn('[TTS] Silent primer failed (autoplay may be blocked):', err.name);
        });
    }
  }

  // Attach unlock to every possible user gesture
  ['touchstart', 'touchend', 'click', 'keydown', 'pointerdown'].forEach(evt => {
    document.addEventListener(evt, unlockAudio, { once: true, passive: true });
  });

  // ── Web Speech API fallback ───────────────────────────────────────────────
  function _loadVoices() {
    if (!('speechSynthesis' in window)) return;
    const voices = window.speechSynthesis.getVoices();
    frenchVoice = voices.find(v => v.lang === 'fr-FR' && !v.localService) ||
                  voices.find(v => v.lang === 'fr-FR') ||
                  voices.find(v => v.lang.startsWith('fr')) ||
                  null;
  }
  if ('speechSynthesis' in window) {
    window.speechSynthesis.onvoiceschanged = _loadVoices;
    _loadVoices();
  }

  function _cleanForFallback(text) {
    return text
      .replace(/https?:\/\/\S+/g, '')
      .replace(/\*{1,3}([^*]+)\*{1,3}/g, '$1')
      .replace(/_{1,3}([^_]+)_{1,3}/g, '$1')
      .replace(/`[^`]*`/g, '')
      .replace(/[*_`#~^[\]()]/g, '')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function _speakFallback(text) {
    if (!State.ttsEnabled || !('speechSynthesis' in window) || !text) {
      _onPlaybackComplete();
      return;
    }
    const cleanText = _cleanForFallback(text);
    if (!cleanText) { _onPlaybackComplete(); return; }

    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(cleanText);
    utterance.lang = 'fr-FR';
    utterance.rate = 0.94;
    utterance.pitch = 0.95;
    if (frenchVoice) utterance.voice = frenchVoice;

    utterance.onstart = () => {
      if (activeResponseId !== currentResponseId) {
        window.speechSynthesis.cancel();
        return;
      }
      ttsStartTime = performance.now();
      _setState(STATES.SPEAKING);
      if (window.UI) window.UI.setVocalState('SPEAKING');
      if (window.SpeechEngine && !State.isListening) window.SpeechEngine.start();
    };
    utterance.onend = () => {
      if (activeResponseId !== currentResponseId) return;
      _setState(STATES.FINISHED);
      isProcessingQueue = false;
      _onPlaybackComplete();
      _processQueue();
    };
    utterance.onerror = () => {
      if (activeResponseId !== currentResponseId) return;
      _setState(STATES.PLAYBACK_ERROR);
      isProcessingQueue = false;
      _onPlaybackComplete();
      _processQueue();
    };
    window.speechSynthesis.speak(utterance);
  }

  // ── Lifecycle callbacks ───────────────────────────────────────────────────
  function _onPlaybackComplete() {
    _setState(STATES.FINISHED);
    if (window.UI) window.UI.setVocalState('FINISHED');
    if (State.continuousMode && window.SpeechEngine) {
      if (window.UI) window.UI.setPhase('standby');
      window.SpeechEngine.triggerRestart();
    } else if (window.UI) {
      window.UI.setPhase('idle');
    }
  }

  // ── Central Barge-In / Interruption Handler ──────────────────────────────
  function interruptSpeech(reason = 'barge_in') {
    console.log('[TTS] interruptSpeech triggered, reason:', reason);
    currentResponseId++; // Invalidate active item and any pending callbacks

    // 1. Immediately stop audio element and cancel source
    if (audioPlayer) {
      try {
        audioPlayer.pause();
        audioPlayer.currentTime = 0;
        audioPlayer.src = '';
      } catch {}
    }
    // 2. Cancel Web Speech API fallback
    if ('speechSynthesis' in window) {
      try { window.speechSynthesis.cancel(); } catch {}
    }

    // 3. Clear queue
    queue.length = 0;
    isProcessingQueue = false;
    currentTtsText = '';

    // 4. Update state to INTERRUPTED
    _setState(STATES.INTERRUPTED);
    if (window.Haptics) window.Haptics.tap();
    if (window.UI) {
      window.UI.setVocalState('INTERRUPTED');
      window.UI.setPhase('interrupted');
    }

    // 5. Seamlessly transition to LISTENING mode (without needing "Jarvis")
    setTimeout(() => {
      _setState(STATES.LISTENING);
      if (window.UI) {
        window.UI.setVocalState('LISTENING');
        window.UI.setPhase('listening');
      }
      if (typeof awaitingDirective !== 'undefined') {
        awaitingDirective = true;
      }
      if (window.SpeechEngine) {
        window.SpeechEngine.start();
      }
    }, 150);
  }

  // ── Queue management ──────────────────────────────────────────────────────
  function _processQueue() {
    if (isProcessingQueue || queue.length === 0) return;

    const item = queue.shift();
    lastItem = item;
    activeResponseId = item.id;
    currentTtsText = item.text || '';
    isProcessingQueue = true;

    if (!State.ttsEnabled) {
      isProcessingQueue = false;
      _onPlaybackComplete();
      _processQueue();
      return;
    }

    _initAudioPlayer();
    _setState(STATES.PREPARING_AUDIO);
    if (window.UI) window.UI.setVocalState('PREPARING_AUDIO');

    if (item.audioBase64) {
      try { audioPlayer.pause(); } catch {}
      audioPlayer.volume = 1;
      audioPlayer.src = 'data:audio/mp3;base64,' + item.audioBase64;

      const playPromise = audioPlayer.play();

      if (playPromise !== undefined) {
        playPromise
          .then(() => {
            // Promise resolved — state updates to SPEAKING on 'playing' event
          })
          .catch((err) => {
            if (activeResponseId !== currentResponseId) return; // Cancelled
            if (err.name === 'NotAllowedError') {
              console.warn('[TTS] Autoplay blocked by Safari. Showing tap button.');
              _setState(STATES.PLAYBACK_BLOCKED);
              isProcessingQueue = false;
            } else if (err.name === 'AbortError') {
              console.warn('[TTS] AbortError, retrying…');
              setTimeout(() => {
                if (activeResponseId !== currentResponseId) return;
                const retryPromise = audioPlayer.play();
                if (retryPromise !== undefined) {
                  retryPromise.catch(() => {
                    _setState(STATES.PLAYBACK_ERROR);
                    isProcessingQueue = false;
                    _onPlaybackComplete();
                    _processQueue();
                  });
                }
              }, 300);
            } else {
              console.warn('[TTS] Audio play error:', err.name, err.message);
              _setState(STATES.PLAYBACK_ERROR);
              isProcessingQueue = false;
              _speakFallback(item.text);
            }
          });
      } else {
        _setState(STATES.SPEAKING);
      }
    } else {
      _speakFallback(item.text);
    }
  }

  // ── Public API ────────────────────────────────────────────────────────────
  function speak(text, audioBase64 = null) {
    if (!text) return;

    currentResponseId++;
    const id = currentResponseId;

    // Enqueue this response
    queue.push({ id, text, audioBase64 });

    // If nothing is playing, start immediately
    if (!isProcessingQueue) {
      _processQueue();
    }
  }

  function replayLast() {
    if (!lastItem) return;
    queue.length = 0;
    isProcessingQueue = false;
    speak(lastItem.text, lastItem.audioBase64);
  }

  function toggle() {
    State.ttsEnabled = !State.ttsEnabled;
    localStorage.setItem('jarvis_tts_enabled', State.ttsEnabled ? 'true' : 'false');
    if (!State.ttsEnabled) {
      interruptSpeech('toggle_off');
      _setState(STATES.IDLE);
    } else {
      speak('Retour vocal activé.');
    }
    return State.ttsEnabled;
  }

  function cancelAll() {
    interruptSpeech('cancel_all');
  }

  function getCurrentText() { return currentTtsText; }
  function getStartTime()   { return ttsStartTime; }

  // Exposed for tests
  function _getState()       { return audioState; }
  function _getQueueLength() { return queue.length; }
  function _getCurrentResponseId() { return currentResponseId; }

  // Wire up the "tap to play" fallback button
  document.addEventListener('DOMContentLoaded', () => {
    _resolveElements();

    if (elPlayBlocked) {
      elPlayBlocked.addEventListener('click', () => {
        if (audioState !== STATES.PLAYBACK_BLOCKED || !lastItem) return;
        isProcessingQueue = false;
        queue.unshift(lastItem);
        _processQueue();
      });
    }

    if (elReplay) {
      elReplay.addEventListener('click', (ev) => {
        ev.stopPropagation();
        replayLast();
      });
    }
  });

  return {
    speak,
    replayLast,
    cancelAll,
    interruptSpeech,
    toggle,
    unlockAudio,
    getCurrentText,
    getStartTime,
    STATES,
    get isSpeaking()   { return audioState === STATES.SPEAKING || audioState === STATES.PREPARING_AUDIO; },
    get isBlocked()    { return audioState === STATES.PLAYBACK_BLOCKED; },
    get queueLength()  { return queue.length; },
    // Internal helpers exposed for unit tests
    _getState,
    _getQueueLength,
    _getCurrentResponseId,
    _setState,
  };
})();

/* =========================================================================
   SOUND FX ENGINE (Pure Web Audio API Synthesis)
   ========================================================================= */
const SoundFX = (() => {
  let ctx = null;

  function _getCtx() {
    if (!ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) ctx = new AudioCtx();
    }
    if (ctx && ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }
    return ctx;
  }

  function play(type) {
    if (!State.soundEnabled) return;
    try {
      const audioCtx = _getCtx();
      if (!audioCtx) return;

      const now = audioCtx.currentTime;

      if (type === 'wake') {
        // Futuristic affirmative dual wake chime (E5 -> E6)
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = 'sine';
        osc.connect(gain);
        gain.connect(audioCtx.destination);

        osc.frequency.setValueAtTime(659.25, now);
        osc.frequency.exponentialRampToValueAtTime(1318.51, now + 0.12);

        gain.gain.setValueAtTime(0.12, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.18);

        osc.start(now);
        osc.stop(now + 0.18);
      } else if (type === 'listen') {
        // High-tech affirmative dual chirp
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = 'sine';
        osc.connect(gain);
        gain.connect(audioCtx.destination);

        osc.frequency.setValueAtTime(880, now);
        osc.frequency.exponentialRampToValueAtTime(1760, now + 0.08);

        gain.gain.setValueAtTime(0.08, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.12);

        osc.start(now);
        osc.stop(now + 0.12);
      } else if (type === 'success') {
        // Ascending harmonic chord
        [523.25, 659.25, 783.99, 1046.50].forEach((freq, i) => {
          const osc = audioCtx.createOscillator();
          const gain = audioCtx.createGain();
          osc.type = 'triangle';
          osc.connect(gain);
          gain.connect(audioCtx.destination);

          const start = now + (i * 0.05);
          osc.frequency.setValueAtTime(freq, start);

          gain.gain.setValueAtTime(0.06, start);
          gain.gain.exponentialRampToValueAtTime(0.001, start + 0.35);

          osc.start(start);
          osc.stop(start + 0.35);
        });
      } else if (type === 'error') {
        // Descending warning alert
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = 'sawtooth';
        osc.connect(gain);
        gain.connect(audioCtx.destination);

        osc.frequency.setValueAtTime(360, now);
        osc.frequency.exponentialRampToValueAtTime(180, now + 0.2);

        gain.gain.setValueAtTime(0.06, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.22);

        osc.start(now);
        osc.stop(now + 0.22);
      } else if (type === 'tap') {
        // Soft haptic tick
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(1200, now);
        gain.gain.setValueAtTime(0.03, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.03);
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start(now);
        osc.stop(now + 0.03);
      }
    } catch {
      // AudioContext blocked or not supported
    }
  }

  function toggle() {
    State.soundEnabled = !State.soundEnabled;
    localStorage.setItem('jarvis_sound_enabled', State.soundEnabled ? 'true' : 'false');
    if (State.soundEnabled) play('listen');
    return State.soundEnabled;
  }

  return { play, toggle };
})();

/* =========================================================================
   HAPTICS
   ========================================================================= */
const Haptics = {
  tap: () => {
    try {
      if (navigator.vibrate) navigator.vibrate(15);
    } catch {}
  },
  success: () => {
    try {
      if (navigator.vibrate) navigator.vibrate([20, 40, 20]);
    } catch {}
  },
  error: () => {
    try {
      if (navigator.vibrate) navigator.vibrate([40, 60, 40]);
    } catch {}
  },
};

/* =========================================================================
   UI CONTROLLER
   ========================================================================= */
const UI = (() => {
  const $ = (id) => document.getElementById(id);

  const arcReactor     = $('arc-reactor');
  const orb            = $('orb');
  const orbIcon        = $('orb-icon');
  const stateLabel     = $('state-label');
  const promptText     = $('prompt-text');
  const micBtn         = $('mic-btn');
  const transcriptEl   = $('transcript-value');
  const resultEl       = $('result-value');
  const stepperWrap    = $('stepper-wrap');
  const stepperList    = $('stepper-list');
  const historyList    = $('history-list');
  const historyCount   = $('history-count');
  const navBadge       = $('nav-history-badge');
  const connEl         = $('connection');
  const connLabel      = $('conn-label');
  const latencyBadge   = $('latency-badge');
  const errorBanner    = $('error-banner');
  const textInput      = $('text-input');
  const soundIcon      = $('sound-icon');
  const ttsIcon        = $('tts-icon');
  const ttsToggle      = $('tts-toggle');
  const wakeToggle     = $('wake-toggle');
  const wakeText       = $('wake-text');
  const ambientGlow    = $('ambient-glow');
  const hudLastCmd     = $('hud-last-cmd');
  const hudLastResp    = $('hud-last-resp');
  const hudResponseCard    = $('hud-response-card');
  const hudResponseBadge   = $('hud-response-badge');
  const hudResponseBody    = $('hud-response-body');
  const hudResponseSources = $('hud-response-sources');
  // Note: btn-replay-audio and btn-play-blocked are wired inside TTSEngine

  const STATE_TEXTS = {
    idle:        'SYSTÈME PRÊT',
    standby:     'EN VEILLE (DITES "JARVIS")',
    listening:   'ÉCOUTE EN COURS…',
    processing:  'ANALYSE IA…',
    executing:   'EXÉCUTION SUR PC…',
    interrupted: '⚡ INTERRUPTION DÉTECTÉE',
    success:     'ACTION EXÉCUTÉE',
    error:       'COMMANDE REFUSÉE',
  };

  const GLOW_COLORS = {
    idle:        'radial-gradient(circle, rgba(0, 240, 255, 0.14) 0%, transparent 70%)',
    standby:     'radial-gradient(circle, rgba(0, 240, 255, 0.18) 0%, transparent 70%)',
    listening:   'radial-gradient(circle, rgba(255, 184, 0, 0.22) 0%, transparent 70%)',
    processing:  'radial-gradient(circle, rgba(0, 240, 255, 0.25) 0%, transparent 70%)',
    executing:   'radial-gradient(circle, rgba(0, 240, 255, 0.25) 0%, transparent 70%)',
    interrupted: 'radial-gradient(circle, rgba(255, 51, 102, 0.32) 0%, transparent 70%)',
    success:     'radial-gradient(circle, rgba(0, 255, 157, 0.24) 0%, transparent 70%)',
    error:       'radial-gradient(circle, rgba(255, 51, 102, 0.22) 0%, transparent 70%)',
  };

  function showResponse(data) {
    if (!hudResponseCard || !hudResponseBody) return;

    hudResponseCard.hidden = false;
    hudResponseCard.setAttribute('data-type', data.type || 'response');

    const badgeLabels = {
      response: '💬 RÉPONSE CONVERSATIONNELLE',
      web_search: '🌐 RECHERCHE WEB EN DIRECT',
      screen_analysis: '👁️ VISION ÉCRAN WINDOWS',
      action: '⚡ ACTION SYSTÈME WINDOWS',
    };

    if (hudResponseBadge) {
      hudResponseBadge.textContent = badgeLabels[data.type] || '💬 RÉPONSE JARVIS';
    }

    const text = data.message || (data.success ? 'Directive accomplie.' : 'Erreur');
    const formatted = text
      .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
      .replace(/\n\n/g, '<br><br>')
      .replace(/\n/g, '<br>');

    hudResponseBody.innerHTML = formatted;

    if (data.type === 'web_search' && data.sources && data.sources.length > 0) {
      if (hudResponseSources) {
        hudResponseSources.hidden = false;
        hudResponseSources.innerHTML = '<span style="font-weight:700;">Sources :</span> ' +
          data.sources.slice(0, 3).map(s =>
            `<a href="${s.url}" target="_blank" rel="noopener">🔗 ${s.title.slice(0, 24)}…</a>`
          ).join('');
      }
    } else if (hudResponseSources) {
      hudResponseSources.hidden = true;
      hudResponseSources.innerHTML = '';
    }
  }

  function setVocalState(state) {
    const VOCAL_BADGES = {
      LISTENING:        '🎙️ J’ÉCOUTE…',
      THINKING:         '🧠 ANALYSE IA…',
      PREPARING_AUDIO:  '⟳ PRÉPARATION AUDIO…',
      SPEAKING:         '🔊 JARVIS PARLE',
      INTERRUPTED:      '⚡ INTERRUPTION',
      IDLE:             'SYSTÈME PRÊT',
      FINISHED:         '✓ TERMINÉ',
      ERROR:            '⚠ ERREUR',
    };
    if (hudResponseBadge && VOCAL_BADGES[state]) {
      hudResponseBadge.textContent = VOCAL_BADGES[state];
    }
    if (state === 'SPEAKING') {
      if (stateLabel) stateLabel.textContent = 'JARVIS PARLE…';
      if (promptText) promptText.textContent = 'Parlez à tout moment pour m’interrompre';
    } else if (state === 'INTERRUPTED') {
      if (stateLabel) stateLabel.textContent = '⚡ INTERRUPTION';
      if (promptText) promptText.textContent = 'Parole coupée… Je vous écoute';
    } else if (state === 'LISTENING') {
      if (stateLabel) stateLabel.textContent = 'J’ÉCOUTE…';
      if (promptText) promptText.textContent = 'Je vous écoute… Parlez clairement';
    } else if (state === 'THINKING') {
      if (stateLabel) stateLabel.textContent = 'ANALYSE IA…';
      if (promptText) promptText.textContent = 'JARVIS traite votre demande…';
    }
  }

  function setPhase(phase, intentType = 'action') {
    State.phase = phase;

    if (arcReactor) arcReactor.dataset.state = phase;
    if (orb) {
      orb.dataset.state = phase;
      orb.setAttribute('aria-pressed', phase === 'listening' ? 'true' : 'false');
    }
    if (stateLabel) {
      stateLabel.dataset.state = phase;
      if (phase === 'success') {
        if (intentType === 'response')             stateLabel.textContent = 'RÉPONSE REÇUE';
        else if (intentType === 'web_search')      stateLabel.textContent = 'RECHERCHE TERMINÉE';
        else if (intentType === 'screen_analysis') stateLabel.textContent = 'ÉCRAN ANALYSÉ';
        else stateLabel.textContent = 'ACTION EXÉCUTÉE';
      } else if (phase === 'processing' || phase === 'executing') {
        stateLabel.textContent = 'ANALYSE IA EN COURS…';
      } else {
        stateLabel.textContent = STATE_TEXTS[phase] || phase.toUpperCase();
      }
    }

    const dashVocal = document.getElementById('dash-vocal-state');
    if (dashVocal) dashVocal.textContent = phase.toUpperCase();

    if (micBtn) {
      if (phase === 'listening') {
        micBtn.setAttribute('data-listening', 'true');
      } else {
        micBtn.removeAttribute('data-listening');
      }
    }

    if (ambientGlow && GLOW_COLORS[phase]) {
      ambientGlow.style.background = GLOW_COLORS[phase];
    }

    if (phase === 'idle') {
      if (orbIcon) orbIcon.textContent = '◉';
      if (promptText) promptText.textContent = 'Touchez le réacteur ou écrivez un ordre';
    } else if (phase === 'standby') {
      if (orbIcon) orbIcon.textContent = '⚡';
      if (promptText) promptText.textContent = '🎙 Micro en veille… Dites « Jarvis » pour commander';
    } else if (phase === 'listening') {
      if (orbIcon) orbIcon.textContent = '◎';
      if (promptText) promptText.textContent = 'Je vous écoute… Parlez clairement';
    } else if (phase === 'processing' || phase === 'executing') {
      if (orbIcon) orbIcon.textContent = '◌';
      if (promptText) promptText.textContent = 'JARVIS traite votre demande…';
    } else if (phase === 'interrupted') {
      if (orbIcon) orbIcon.textContent = '⚡';
      if (promptText) promptText.textContent = 'JARVIS s’est arrêté… Je vous écoute';
    } else if (phase === 'success') {
      if (intentType === 'response') {
        if (orbIcon) orbIcon.textContent = '💬';
        if (promptText) promptText.textContent = 'Réponse conversationnelle prête ci-dessous';
      } else if (intentType === 'web_search') {
        if (orbIcon) orbIcon.textContent = '🌐';
        if (promptText) promptText.textContent = 'Recherche web effectuée ci-dessous';
      } else if (intentType === 'screen_analysis') {
        if (orbIcon) orbIcon.textContent = '👁️';
        if (promptText) promptText.textContent = 'Analyse de l’écran terminée ci-dessous';
      } else {
        if (orbIcon) orbIcon.textContent = '✓';
        if (promptText) promptText.textContent = 'Action exécutée avec succès sur Windows';
      }
    } else if (phase === 'error') {
      if (orbIcon) orbIcon.textContent = '✕';
      if (promptText) promptText.textContent = 'Impossible d’exécuter la directive';
    }
  }

  function setTranscript(text) {
    if (transcriptEl) transcriptEl.textContent = text || '—';
    if (hudLastCmd) hudLastCmd.textContent = text || '—';
  }

  function setResult(content, isError = false) {
    const textOnly = typeof content === 'string' ? content.replace(/<[^>]+>/g, '').trim() : '';
    if (resultEl) {
      resultEl.innerHTML = content;
      resultEl.style.color = isError ? 'var(--ruby)' : 'var(--text-main)';
    }
    if (hudLastResp) {
      hudLastResp.textContent = textOnly;
      hudLastResp.style.color = isError ? 'var(--ruby)' : 'var(--cyan)';
    }
  }

  function renderPlanStepper(actionsExecuted) {
    if (!stepperWrap || !stepperList) return;

    if (!actionsExecuted || actionsExecuted.length <= 1) {
      stepperWrap.hidden = true;
      stepperList.innerHTML = '';
      return;
    }

    stepperWrap.hidden = false;
    stepperList.innerHTML = actionsExecuted.map((step, idx) => {
      const cls = step.success ? 'success' : (step.error ? 'error' : '');
      const icon = step.success ? '✓' : (step.error ? '✕' : '…');
      const targetStr = step.target ? ` : « ${step.target} »` : '';
      return `
        <div class="step-item ${cls}">
          <span class="step-num">${idx + 1}.</span>
          <span class="step-action">${step.action}${targetStr}</span>
          <span class="step-status">${icon}</span>
        </div>
      `;
    }).join('');
  }

  let historyItems = [];

  function addHistory(command, result, success) {
    const time = new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
    historyItems.unshift({ command, result, success, time });
    if (historyItems.length > 25) historyItems.pop();
    renderHistory();
  }

  function clearHistory() {
    historyItems = [];
    renderHistory();
  }

  function renderHistory() {
    if (!historyList) return;
    if (historyCount) historyCount.textContent = historyItems.length;
    if (navBadge) navBadge.textContent = historyItems.length;

    if (historyItems.length === 0) {
      historyList.innerHTML = '<div class="history-empty">Aucune action enregistrée</div>';
      return;
    }

    historyList.innerHTML = historyItems.map((item, idx) => `
      <div class="history-item">
        <div class="history-info">
          <span class="history-cmd">${item.success ? '✓' : '✕'} ${item.command}</span>
          <span class="history-time">${item.time} &bull; ${item.result || ''}</span>
        </div>
        <button class="btn-rerun" data-idx="${idx}" title="Réexécuter">↺</button>
      </div>
    `).join('');
  }

  function setConnection(status, latency = null) {
    State.connection = status;
    if (connEl) connEl.dataset.state = status;

    if (connLabel) {
      if (status === 'connected')   connLabel.textContent = 'En ligne';
      else if (status === 'error') connLabel.textContent = 'Hors ligne';
      else                         connLabel.textContent = 'Connexion…';
    }

    if (latencyBadge) {
      if (latency !== null && status === 'connected') {
        latencyBadge.textContent = `${latency}ms`;
        latencyBadge.style.color = latency < 40 ? 'var(--mint)' : (latency < 120 ? 'var(--amber)' : 'var(--ruby)');
      } else {
        latencyBadge.textContent = '—';
      }
    }
  }

  function showError(msg) {
    if (!errorBanner) return;
    errorBanner.textContent = msg;
    errorBanner.hidden = false;
  }

  function hideError() {
    if (errorBanner) errorBanner.hidden = true;
  }

  function updateSoundIcon(enabled) {
    if (soundIcon) soundIcon.textContent = enabled ? '🔊' : '🔇';
  }

  function updateTTSIcon(enabled) {
    if (ttsIcon) ttsIcon.textContent = enabled ? '🗣️' : '🤐';
    if (ttsToggle) ttsToggle.classList.toggle('active', enabled);
  }

  function updateWakeButton(active) {
    if (wakeToggle) wakeToggle.classList.toggle('active', active);
    if (wakeText) wakeText.textContent = active ? 'Mains Libres ON' : 'Mains Libres';
  }

  return {
    setPhase,
    setVocalState,
    setTranscript,
    setResult,
    renderPlanStepper,
    addHistory,
    clearHistory,
    getHistoryItem: (idx) => historyItems[idx],
    setConnection,
    showError,
    hideError,
    updateSoundIcon,
    updateTTSIcon,
    updateWakeButton,
    showResponse,
  };
})();

/* =========================================================================
   TAB CONTROLLER
   ========================================================================= */
const TabController = (() => {
  function switchTab(tabId) {
    Haptics.tap();
    State.activeTab = tabId;

    document.querySelectorAll('.nav-tab').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.tab === tabId);
    });

    document.querySelectorAll('.view-pane').forEach(pane => {
      pane.classList.toggle('active', pane.id === `view-${tabId}`);
    });
  }

  function init() {
    document.querySelectorAll('.nav-tab').forEach(btn => {
      btn.addEventListener('click', () => {
        const tab = btn.dataset.tab;
        if (tab) switchTab(tab);
      });
    });
  }

  return { init, switchTab };
})();

/* =========================================================================
   VOLUME CONTROLLER
   ========================================================================= */
const VolumeController = (() => {
  let debounceTimer = null;
  const slider = document.getElementById('vol-slider');
  const badge  = document.getElementById('vol-level-val');

  function updateDisplay(val) {
    if (badge) badge.textContent = `${val}%`;
    if (slider) slider.value = val;
    State.currentVolume = val;
  }

  function sendVolume(level) {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      dispatchRemoteAction('volume_set', '', { level });
    }, 180);
  }

  function init() {
    if (slider) {
      slider.addEventListener('input', (ev) => {
        const val = Number(ev.target.value);
        if (badge) badge.textContent = `${val}%`;
        State.currentVolume = val;
      });

      slider.addEventListener('change', (ev) => {
        const val = Number(ev.target.value);
        sendVolume(val);
      });
    }

    const presetsRow = document.querySelector('.presets-row');
    if (presetsRow) {
      presetsRow.addEventListener('click', (ev) => {
        const btn = ev.target.closest('.deck-btn');
        if (!btn) return;
        const rawParam = btn.dataset.param || '';
        const match = rawParam.match(/level=(\d+)/);
        if (match) {
          const val = Number(match[1]);
          updateDisplay(val);
        }
      });
    }
  }

  return { init, updateDisplay };
})();

/* =========================================================================
   API CLIENT (V0.6)
   ========================================================================= */
const AgentClient = (() => {
  function getAuthHeaders() {
    const headers = { 'Content-Type': 'application/json' };
    const token = localStorage.getItem('jarvis_auth_token');
    if (token) {
      headers['Authorization'] = `Bearer ${token.trim()}`;
    }
    return headers;
  }

  async function ping() {
    const t0 = performance.now();
    const res = await fetch(`${CONFIG.AGENT_URL}/health`, {
      method: 'GET',
      cache: 'no-store',
      signal: AbortSignal.timeout(3000),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const t1 = performance.now();
    return Math.round(t1 - t0);
  }

  async function getStatus() {
    const res = await fetch(`${CONFIG.AGENT_URL}/status`, {
      method: 'GET',
      headers: getAuthHeaders(),
      cache: 'no-store',
      signal: AbortSignal.timeout(4000),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  async function sendVoice(transcript) {
    const res = await fetch(`${CONFIG.AGENT_URL}/voice`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({ transcript }),
      signal: AbortSignal.timeout(15000),
    });
    if (res.status === 401) {
      if (typeof AuthManager !== 'undefined') {
        AuthManager.promptAuth("Authentification requise pour les commandes vocales.");
      }
      throw new Error("401 Unauthorized");
    }
    return res.json();
  }

  async function sendCommand(action, target = '', params = {}) {
    const res = await fetch(`${CONFIG.AGENT_URL}/command`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({ action, target: target || '', params }),
      signal: AbortSignal.timeout(8000),
    });
    if (res.status === 401) {
      if (typeof AuthManager !== 'undefined') {
        AuthManager.promptAuth("Authentification requise pour cette action.");
      }
      throw new Error("401 Unauthorized");
    }
    return res.json();
  }

  async function getQuickCommands() {
    const res = await fetch(`${CONFIG.AGENT_URL}/api/quick-commands`, {
      method: 'GET',
      headers: getAuthHeaders(),
      cache: 'no-store',
      signal: AbortSignal.timeout(4000),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  async function executeQuickCommand(commandId) {
    const res = await fetch(`${CONFIG.AGENT_URL}/api/quick-commands/${encodeURIComponent(commandId)}`, {
      method: 'POST',
      headers: getAuthHeaders(),
      signal: AbortSignal.timeout(12000),
    });
    if (res.status === 401) {
      if (typeof AuthManager !== 'undefined') {
        AuthManager.promptAuth("Authentification requise pour ce workflow.");
      }
      throw new Error("401 Unauthorized");
    }
    return res.json();
  }

  return { ping, getStatus, sendVoice, sendCommand, getQuickCommands, executeQuickCommand, getAuthHeaders };
})();

/* =========================================================================
   SPEECH RECOGNITION (iOS Safari & Hands-Free Engine)
   ========================================================================= */
const SpeechEngine = (() => {
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

  if (!SpeechRec) {
    return {
      supported: false,
      start: () => {},
      stop: () => {},
      triggerRestart: () => {},
    };
  }

  let recognition = null;
  let shouldRun = false;
  let restartTimeout = null;

  function _createInstance() {
    const rec = new SpeechRec();
    rec.lang = CONFIG.SPEECH_LANG;
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;

    rec.onstart = () => {
      State.isListening = true;
      UI.hideError();
      if (!State.continuousMode) {
        UI.setPhase('listening');
        SoundFX.play('listen');
      }
    };

    rec.onresult = (ev) => {
      let interim = '';
      let finalTranscript = '';

      for (let i = ev.resultIndex; i < ev.results.length; ++i) {
        const item = ev.results[i];
        if (item.isFinal) {
          finalTranscript += item[0].transcript;
        } else {
          interim += item[0].transcript;
        }
      }

      handleSpokenInput(interim.trim(), finalTranscript.trim());
    };

    rec.onerror = (ev) => {
      const err = ev.error;
      if (err === 'no-speech') return; // Silence is normal in continuous standby

      if (err === 'not-allowed') {
        shouldRun = false;
        State.isListening = false;
        UI.setPhase('error');
        UI.showError("Accès microphone refusé. Autorisez le micro dans Réglages > Safari.");
        return;
      }

      if (shouldRun && State.continuousMode) {
        _scheduleRestart(400);
      }
    };

    rec.onend = () => {
      State.isListening = false;
      if (shouldRun && State.continuousMode) {
        _scheduleRestart(120);
      } else if (!shouldRun) {
        UI.setPhase('idle');
      }
    };

    return rec;
  }

  function _scheduleRestart(delay = 150) {
    if (restartTimeout) clearTimeout(restartTimeout);
    restartTimeout = setTimeout(() => {
      if (shouldRun && !State.isListening) {
        try {
          recognition = _createInstance();
          recognition.start();
        } catch {}
      }
    }, delay);
  }

  function start() {
    shouldRun = true;
    if (restartTimeout) clearTimeout(restartTimeout);
    try {
      if (!recognition) recognition = _createInstance();
      recognition.start();
    } catch {
      _scheduleRestart(200);
    }
  }

  function stop() {
    shouldRun = false;
    if (restartTimeout) clearTimeout(restartTimeout);
    if (recognition) {
      try { recognition.stop(); } catch {}
    }
    State.isListening = false;
  }

  function triggerRestart() {
    if (shouldRun && State.continuousMode) {
      _scheduleRestart(100);
    }
  }

  return {
    supported: true,
    start,
    stop,
    triggerRestart,
  };
})();

/* =========================================================================
   COMMAND PROCESSING & HANDS-FREE LOGIC (V0.4.3 Barge-In Enabled)
   ========================================================================= */
let awaitingDirective = false;
let directiveTimeout = null;

function handleSpokenInput(interim, final) {
  const currentSpeech = final || interim;
  if (!currentSpeech) return;

  // ── Barge-In / Interruption detection during JARVIS speech ─────────────
  if (TTSEngine.isSpeaking) {
    const elapsedSinceStart = performance.now() - TTSEngine.getStartTime();
    const GRACE_PERIOD_MS = 380; // Avoid onset audio clicks / transients

    if (elapsedSinceStart > GRACE_PERIOD_MS) {
      const isEcho = isSelfVoiceEcho(currentSpeech, TTSEngine.getCurrentText());
      if (!isEcho) {
        console.log('[BargeIn] User voice confirmed during TTS:', currentSpeech);
        TTSEngine.interruptSpeech('user_voice');

        // Prime the engine to accept directive directly without saying "Jarvis" again!
        awaitingDirective = true;
        UI.setTranscript(currentSpeech);
        UI.setResult('⚡ Interrompu. Je vous écoute…');

        // If the user already finished a complete phrase:
        if (final && final.length >= CONFIG.MIN_TRANSCRIPT_LEN) {
          if (directiveTimeout) clearTimeout(directiveTimeout);
          awaitingDirective = false;
          processTranscript(final);
        } else {
          // Set a timeout in case user stopped at "Attends !"
          if (directiveTimeout) clearTimeout(directiveTimeout);
          directiveTimeout = setTimeout(() => {
            if (awaitingDirective) {
              awaitingDirective = false;
              if (State.continuousMode) {
                UI.setPhase('standby');
                UI.setResult('En veille… Dites « Jarvis ».');
              } else {
                UI.setPhase('idle');
              }
            }
          }, 7000);
        }
        return;
      } else {
        // Ignored as self-voice speaker bleed
        return;
      }
    } else {
      // Within grace period, ignore
      return;
    }
  }

  if (State.continuousMode) {
    // Mode Mains Libres avec détection du mot-clé "Jarvis"
    if (!awaitingDirective) {
      if (WakeWord.hasWakeWord(currentSpeech)) {
        SoundFX.play('wake');
        Haptics.success();

        const extracted = WakeWord.extractCommand(currentSpeech);
        if (extracted.length >= CONFIG.MIN_TRANSCRIPT_LEN) {
          // Commande prononcée d'une seule traite ("Jarvis monte le volume")
          UI.setPhase('listening');
          UI.setTranscript(currentSpeech);
          processTranscript(extracted);
        } else {
          // Mot-clé seul ("Jarvis") -> Prise de parole immédiate
          awaitingDirective = true;
          UI.setPhase('listening');
          UI.setTranscript('⚡ JARVIS');
          UI.setResult('⚡ À vos ordres. Quelle est votre directive ?');

          if (directiveTimeout) clearTimeout(directiveTimeout);
          directiveTimeout = setTimeout(() => {
            if (awaitingDirective) {
              awaitingDirective = false;
              UI.setPhase('standby');
              UI.setResult('En veille… Dites « Jarvis ».');
            }
          }, 7000);
        }
      }
    } else {
      // En attente de la directive après réveil ou après interruption
      UI.setTranscript(currentSpeech);
      if (final && final.length >= CONFIG.MIN_TRANSCRIPT_LEN) {
        clearTimeout(directiveTimeout);
        awaitingDirective = false;
        processTranscript(final);
      }
    }
  } else {
    // Mode Push-to-Talk standard
    UI.setTranscript(currentSpeech);
    if (final && final.length >= CONFIG.MIN_TRANSCRIPT_LEN) {
      SpeechEngine.stop();
      processTranscript(final);
    }
  }
}

async function processTranscript(transcript) {
  if (!transcript || transcript.length < CONFIG.MIN_TRANSCRIPT_LEN) return;

  UI.setVocalState('THINKING');
  UI.setPhase('executing');
  UI.setTranscript(transcript);
  UI.setResult('Analyse IA & planification…');
  UI.renderPlanStepper([]);

  try {
    const data = await AgentClient.sendVoice(transcript);

    if (data.success) {
      UI.setPhase('success', data.type);
      SoundFX.play('success');
      Haptics.success();

      // Show prominent response in HUD Holographic card
      UI.showResponse(data);

      const typeLabels = {
        response: '💬 [Réponse Conversationnelle]',
        web_search: '🌐 [Recherche Web en direct]',
        screen_analysis: '👁️ [Vision Écran]',
        action: '⚡ [Action Système]',
      };

      const rawMsg = data.message || 'Directive exécutée avec succès.';
      const badge = typeLabels[data.type] || '';
      let displayHtml = badge ? `<div style="font-size:0.68rem;font-weight:800;color:var(--cyan);letter-spacing:0.08em;margin-bottom:6px;">${badge}</div>${rawMsg}` : rawMsg;

      if (data.type === 'web_search' && data.sources && data.sources.length > 0) {
        const sourcePills = data.sources.slice(0, 3).map(s => 
          `<a href="${s.url}" target="_blank" rel="noopener" style="display:inline-block;padding:2px 8px;margin:3px 4px 0 0;background:rgba(0,240,255,0.12);border:1px solid rgba(0,240,255,0.3);border-radius:999px;font-size:0.68rem;color:var(--cyan);text-decoration:none;">🔗 ${s.title.slice(0, 24)}…</a>`
        ).join('');
        displayHtml += `<div style="margin-top:10px;font-size:0.72rem;color:var(--text-dim);"><span style="font-weight:700;">Sources :</span> ${sourcePills}</div>`;
      }

      UI.setResult(displayHtml);
      UI.addHistory(transcript, rawMsg, true);
      UI.renderPlanStepper(data.actions_executed || []);

      // Vocal response via Neural Audio MP3 (or Web Speech API fallback)
      TTSEngine.speak(rawMsg, data.audio_base64);
    } else {
      UI.setPhase('error');
      SoundFX.play('error');
      Haptics.error();

      const errMsg = data.message || data.error || 'Directive non reconnue.';
      UI.showResponse({ type: 'action', message: errMsg, success: false });
      UI.setResult(errMsg, true);
      UI.addHistory(transcript, errMsg, false);

      TTSEngine.speak(errMsg, data.audio_base64);
    }
  } catch (err) {
    UI.setPhase('error');
    SoundFX.play('error');
    Haptics.error();
    const netErr = `Erreur réseau: ${err.message}`;
    UI.setResult(netErr, true);
  }

  // Restore state after speech has completely finished
  const checkFinished = () => {
    if (!TTSEngine.isSpeaking) {
      if (State.continuousMode) {
        UI.setPhase('standby');
        SpeechEngine.triggerRestart();
      } else {
        UI.setPhase('idle');
      }
    } else {
      setTimeout(checkFinished, 600);
    }
  };
  setTimeout(checkFinished, 3800);
}

/* =========================================================================
   REMOTE DECK ACTIONS
   ========================================================================= */
async function dispatchRemoteAction(action, target = '', params = {}) {
  Haptics.tap();
  SoundFX.play('tap');

  UI.setPhase('executing');
  UI.setTranscript(`[Télécommande] ${action} ${target || ''}`.trim());
  UI.setResult('Transmission directe au PC…');

  try {
    const data = await AgentClient.sendCommand(action, target, params);
    if (data.success) {
      UI.setPhase('success');
      SoundFX.play('success');
      Haptics.success();

      const msg = data.message || 'Action exécutée.';
      UI.setResult(msg);
      UI.addHistory(`[Remote] ${action} ${target}`.trim(), msg, true);

      // Vocal response via TTS
      TTSEngine.speak(msg);
    } else {
      UI.setPhase('error');
      SoundFX.play('error');
      Haptics.error();

      const err = data.error || 'Erreur lors de l’action.';
      UI.setResult(err, true);
      UI.addHistory(`[Remote] ${action} ${target}`.trim(), err, false);

      TTSEngine.speak(err);
    }
  } catch (err) {
    UI.setPhase('error');
    SoundFX.play('error');
    UI.setResult(`Erreur: ${err.message}`, true);
  }

  setTimeout(() => {
    if (State.phase === 'success' || State.phase === 'error') {
      if (State.continuousMode) {
        UI.setPhase('standby');
        SpeechEngine.triggerRestart();
      } else {
        UI.setPhase('idle');
      }
    }
  }, 2800);
}

/* =========================================================================
   EVENT LISTENERS & LIFECYCLE
   ========================================================================= */
function toggleContinuousMode() {
  Haptics.tap();
  State.continuousMode = !State.continuousMode;
  localStorage.setItem('jarvis_continuous_mode', State.continuousMode ? 'true' : 'false');
  UI.updateWakeButton(State.continuousMode);

  if (State.continuousMode) {
    SoundFX.play('listen');
    UI.setPhase('standby');
    SpeechEngine.start();
  } else {
    SpeechEngine.stop();
    UI.setPhase('idle');
  }
}

function toggleMic() {
  Haptics.tap();

  if (State.continuousMode) {
    if (awaitingDirective) {
      awaitingDirective = false;
      UI.setPhase('standby');
      UI.setResult('En veille… Dites « Jarvis ».');
      return;
    }
    // In continuous mode, tapping reactor triggers directive listen immediately
    SoundFX.play('listen');
    awaitingDirective = true;
    UI.setPhase('listening');
    UI.setTranscript('⚡ JARVIS');
    UI.setResult('⚡ Je vous écoute… Parlez.');
    return;
  }

  if (State.isListening) {
    SpeechEngine.stop();
    State.isListening = false;
    UI.setPhase('idle');
    return;
  }

  SpeechEngine.start();
}

function setupListeners() {
  // Orb & Mic button triggers
  const orb = document.getElementById('orb');
  if (orb) orb.addEventListener('click', toggleMic);

  const micBtn = document.getElementById('mic-btn');
  if (micBtn) micBtn.addEventListener('click', toggleMic);

  // Wake-Word Mode Toggle
  const wakeToggle = document.getElementById('wake-toggle');
  if (wakeToggle) {
    wakeToggle.addEventListener('click', toggleContinuousMode);
    UI.updateWakeButton(State.continuousMode);
  }

  // TTS Voice Toggle
  const ttsToggle = document.getElementById('tts-toggle');
  if (ttsToggle) {
    ttsToggle.addEventListener('click', () => {
      Haptics.tap();
      const enabled = TTSEngine.toggle();
      UI.updateTTSIcon(enabled);
    });
    UI.updateTTSIcon(State.ttsEnabled);
  }

  // Sound SFX Toggle
  const soundToggle = document.getElementById('sound-toggle');
  if (soundToggle) {
    soundToggle.addEventListener('click', () => {
      Haptics.tap();
      const enabled = SoundFX.toggle();
      UI.updateSoundIcon(enabled);
    });
    UI.updateSoundIcon(State.soundEnabled);
  }

  // Suggestion Chips
  const suggestions = document.getElementById('suggestions');
  if (suggestions) {
    suggestions.addEventListener('click', (ev) => {
      const chip = ev.target.closest('.chip');
      if (chip && chip.dataset.cmd) {
        processTranscript(chip.dataset.cmd);
      }
    });
  }

  // Remote Deck Button Clicks (Delegated)
  const viewRemote = document.getElementById('view-remote');
  if (viewRemote) {
    viewRemote.addEventListener('click', (ev) => {
      const btn = ev.target.closest('.deck-btn');
      if (!btn) return;

      const action = btn.dataset.action;
      const target = btn.dataset.target || '';
      const rawParam = btn.dataset.param || '';

      const params = {};
      if (rawParam) {
        const [k, v] = rawParam.split('=');
        if (k && v) params[k] = isNaN(v) ? v : Number(v);
      }

      if (action) {
        dispatchRemoteAction(action, target, params);
      }
    });
  }

  // Text Input Send
  const textInput = document.getElementById('text-input');
  const textSendBtn = document.getElementById('text-send-btn');

  function sendText() {
    if (!textInput) return;
    const text = textInput.value.trim();
    if (text) {
      textInput.value = '';
      textInput.blur();
      processTranscript(text);
    }
  }

  if (textSendBtn) textSendBtn.addEventListener('click', sendText);
  if (textInput) {
    textInput.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') sendText();
    });
  }

  // History Re-run & Clear
  const historyList = document.getElementById('history-list');
  if (historyList) {
    historyList.addEventListener('click', (ev) => {
      const btn = ev.target.closest('.btn-rerun');
      if (!btn) return;
      const idx = Number(btn.dataset.idx);
      const item = UI.getHistoryItem(idx);
      if (item && item.command) {
        processTranscript(item.command);
      }
    });
  }

  const btnClear = document.getElementById('btn-clear-history');
  if (btnClear) {
    btnClear.addEventListener('click', () => {
      Haptics.tap();
      UI.clearHistory();
    });
  }
}

/* =========================================================================
   AUTH MANAGER (V0.6)
   ========================================================================= */
const AuthManager = (() => {
  const modal = document.getElementById('auth-modal');
  const tokenInput = document.getElementById('auth-token-input');
  const saveBtn = document.getElementById('btn-save-auth');
  const clearBtn = document.getElementById('btn-clear-auth');
  const closeBtn = document.getElementById('btn-close-auth');
  const statusInfo = document.getElementById('auth-status-info');
  const toggleBtn = document.getElementById('auth-toggle');

  function getToken() {
    return localStorage.getItem('jarvis_auth_token') || '';
  }

  function setToken(val) {
    if (val && val.trim()) {
      localStorage.setItem('jarvis_auth_token', val.trim());
    } else {
      localStorage.removeItem('jarvis_auth_token');
    }
    updateBadge();
  }

  function updateBadge() {
    if (!toggleBtn) return;
    const hasToken = !!getToken();
    toggleBtn.classList.toggle('active', hasToken);
  }

  function show(msg = '') {
    if (!modal) return;
    modal.hidden = false;
    if (tokenInput) {
      tokenInput.value = getToken();
      tokenInput.focus();
    }
    if (statusInfo) {
      statusInfo.textContent = msg || (getToken() ? 'Clé enregistrée.' : 'Aucune clé configurée.');
      statusInfo.className = 'auth-status-info ' + (msg ? 'warning' : 'neutral');
    }
  }

  function hide() {
    if (!modal) return;
    modal.hidden = true;
  }

  function promptAuth(reason) {
    show(reason);
    if (UI && UI.showError) {
      UI.showError(`🔒 401 Non autorisé — Saisissez votre clé API.`);
    }
  }

  function init() {
    updateBadge();
    if (toggleBtn) {
      toggleBtn.addEventListener('click', () => show());
    }
    if (closeBtn) {
      closeBtn.addEventListener('click', () => hide());
    }
    if (modal) {
      const backdrop = modal.querySelector('.hud-modal-backdrop');
      if (backdrop) backdrop.addEventListener('click', () => hide());
    }
    if (saveBtn) {
      saveBtn.addEventListener('click', () => {
        const val = tokenInput ? tokenInput.value : '';
        setToken(val);
        if (statusInfo) {
          statusInfo.textContent = 'Clé enregistrée avec succès.';
          statusInfo.className = 'auth-status-info success';
        }
        setTimeout(() => hide(), 600);
      });
    }
    if (clearBtn) {
      clearBtn.addEventListener('click', () => {
        setToken('');
        if (tokenInput) tokenInput.value = '';
        if (statusInfo) {
          statusInfo.textContent = 'Clé supprimée.';
          statusInfo.className = 'auth-status-info warning';
        }
      });
    }
  }

  return { getToken, setToken, show, hide, promptAuth, init };
})();

/* =========================================================================
   REMOTE STATUS DASHBOARD (V0.6)
   ========================================================================= */
const Dashboard = (() => {
  const versionEl = document.getElementById('hud-server-version');
  const connTypeEl = document.getElementById('dash-connection-type');
  const pingEl = document.getElementById('dash-ping');
  const llmEl = document.getElementById('dash-llm');
  const ttsEl = document.getElementById('dash-tts');
  const uptimeEl = document.getElementById('dash-uptime');
  const vocalStateEl = document.getElementById('dash-vocal-state');

  function formatUptime(seconds) {
    if (!seconds && seconds !== 0) return '—';
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    if (h > 0) return `${h}h ${m}m`;
    if (m > 0) return `${m}m ${s}s`;
    return `${s}s`;
  }

  function detectConnectionType() {
    const host = window.location.hostname;
    if (host.startsWith('100.')) return 'Tailscale';
    if (host === 'localhost' || host === '127.0.0.1') return 'Loopback';
    if (host.startsWith('192.168.') || host.startsWith('10.')) return 'LAN WiFi';
    return 'Distant';
  }

  function update(data, latency) {
    if (versionEl && data.version) {
      versionEl.textContent = `v${data.version}`;
    }
    if (connTypeEl) {
      const type = detectConnectionType();
      connTypeEl.textContent = type;
      connTypeEl.className = 'dash-val ' + (type === 'Tailscale' ? 'tailscale' : 'online');
    }
    if (pingEl && latency !== undefined) {
      pingEl.textContent = `${latency} ms`;
      pingEl.className = 'dash-val ' + (latency < 100 ? 'online' : latency < 300 ? 'warning' : 'offline');
    }
    if (llmEl && data.llm) {
      llmEl.textContent = data.llm.configured ? 'Gemini 2.5' : 'Non config';
      llmEl.className = 'dash-val ' + (data.llm.configured ? 'online' : 'warning');
    }
    if (ttsEl && data.tts) {
      ttsEl.textContent = 'Edge Neural';
      ttsEl.className = 'dash-val online';
    }
    if (uptimeEl && data.uptime_seconds !== undefined) {
      uptimeEl.textContent = formatUptime(data.uptime_seconds);
    }
    if (vocalStateEl) {
      vocalStateEl.textContent = (State.phase || 'idle').toUpperCase();
    }
  }

  function setOffline() {
    if (pingEl) pingEl.textContent = 'Échec';
    if (connTypeEl) connTypeEl.textContent = 'Déconnecté';
  }

  return { update, setOffline };
})();

/* =========================================================================
   QUICK COMMANDS WORKFLOW MANAGER (V0.6)
   ========================================================================= */
const WorkflowsManager = (() => {
  async function runWorkflow(commandId, btnEl) {
    if (btnEl) btnEl.classList.add('loading');
    UI.setPhase('executing');
    SoundFX.play('click');
    Haptics.light();
    try {
      const result = await AgentClient.executeQuickCommand(commandId);
      if (result.success) {
        UI.setPhase('success');
        SoundFX.play('success');
        Haptics.success();
        UI.setResult(result.message);
        UI.addHistory(`[Workflow] ${result.name || commandId}`, result.message, true);
        TTSEngine.speak(result.message);
      } else {
        UI.setPhase('error');
        SoundFX.play('error');
        Haptics.error();
        const err = result.message || 'Erreur lors de l\'exécution du workflow.';
        UI.setResult(err, true);
        UI.addHistory(`[Workflow] ${commandId}`, err, false);
      }
    } catch (err) {
      UI.setPhase('error');
      SoundFX.play('error');
      Haptics.error();
      UI.setResult(`Erreur workflow: ${err.message}`, true);
    } finally {
      if (btnEl) btnEl.classList.remove('loading');
      setTimeout(() => {
        if (State.phase === 'success' || State.phase === 'error') {
          if (State.continuousMode) {
            UI.setPhase('standby');
            SpeechEngine.triggerRestart();
          } else {
            UI.setPhase('idle');
          }
        }
      }, 3000);
    }
  }

  function init() {
    document.querySelectorAll('[data-workflow]').forEach(btn => {
      btn.addEventListener('click', () => {
        const cmdId = btn.getAttribute('data-workflow');
        if (cmdId) runWorkflow(cmdId, btn);
      });
    });
  }

  return { runWorkflow, init };
})();

/* =========================================================================
   HEARTBEAT & TELEMETRY
   ========================================================================= */
function startHeartbeat() {
  async function check() {
    try {
      const latency = await AgentClient.ping();
      UI.setConnection('connected', latency);
      AgentClient.getStatus().then(statusData => {
        Dashboard.update(statusData, latency);
      }).catch(() => {});
    } catch {
      UI.setConnection('error');
      Dashboard.setOffline();
    }
  }

  check();
  setInterval(check, CONFIG.HEALTH_INTERVAL);
}

/* =========================================================================
   APP INITIALIZATION
   ========================================================================= */
document.addEventListener('DOMContentLoaded', () => {
  TabController.init();
  VolumeController.init();
  AuthManager.init();
  WorkflowsManager.init();
  setupListeners();
  startHeartbeat();

  if (SpeechEngine.supported) {
    State.speechSupported = true;
    if (State.continuousMode) {
      UI.setPhase('standby');
      SpeechEngine.start();
    } else {
      UI.setPhase('idle');
    }
  } else {
    UI.setPhase('idle');
    UI.showError("Reconnaissance vocale non disponible sur ce navigateur. Utilisez Safari iOS.");
  }
});
