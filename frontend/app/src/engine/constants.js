// constants.js — tuning knobs shared across the interview engine: phase
// list, VAD/silence-detection thresholds, interrupt timing, token refresh
// interval. Change these to adjust turn-taking feel without touching logic.
export const PHASES = [
  "GREETING", "ROLE_CONFIRMATION", "EXPERIENCE_DEEP_DIVE", "PROJECTS_DISCUSSION",
  "SKILLS_COVERAGE", "JD_ALIGNMENT", "BEHAVIORAL", "CANDIDATE_QUESTIONS", "CLOSING"
];

/* ── AI Interrupt ── */
export const AI_INTERRUPT_FIRST = 300;   // trigger first analysis after this many words (min for a complete answer)
export const AI_INTERRUPT_STRIDE = 30;    // re-check every this many additional words

/* ── Silence Watch ── */
export const ENERGY_LATCH_MS = 1500;  // ms of no speech before silence is confirmed
                                       // was 700ms — too short, mid-sentence pauses triggered it
export const STT_VAD_RECENCY_MS = 2500; // Allow for STT response latency after detected speech

/* ── Approach 4: Prosody & Intonation Analysis ── */
export const PROSODY_HOLD_WINDOW_MS = 2000;  // how long a single cue keeps timers suppressed
export const FILLER_REGEX = /\b(um+|uh+|erm+|hmm+|so|like|well|actually|you know)\s*$/i;

/* ── Breath-pause grace window ── */
export const TURN_END_GRACE_MS = 1500; // breathing-pause tolerance after a finalized STT phrase

/* ── Interrupt classification ── */
export const AI_INTERRUPT_EARLY_MS = 1500; // candidate cutting the AI off within this many ms of
                                            // TurnStart is treated as "AI spoke over the candidate"
export const POST_SPEECH_MS = 6000;  // ms of silence after speech → post-speech action
export const SILENCE_TIER1_MS = 10000; // ms of accumulated silence → tier 1 rephrase nudge
export const SILENCE_TIER2_MS = 20000; // ms cumulative silence → tier 2 move on
export const SW_POLL_MS = 300;         // silence watch polling interval

/* ── Camera Integrity Monitor (MediaPipe Face Landmarker) ── */
export const INTEGRITY_DETECT_INTERVAL_MS = 500;    // how often we run detection (2 fps is enough)
export const INTEGRITY_NO_FACE_MS = 5000;           // sustained no-face before flagging
export const INTEGRITY_MULTI_FACE_MS = 2000;        // multiple faces is higher-confidence, shorter threshold
export const INTEGRITY_AWAY_YAW_DEG = 28;           // head-turn angle considered "looking away"
export const INTEGRITY_AWAY_MS = 8000;              // sustained away-gaze before flagging
export const INTEGRITY_WARN_COOLDOWN_MS = 30000;    // don't re-warn for the same issue within this window

/* ── Token refresh — Azure tokens expire in 10 min; we refresh every 9 min ── */
export const TOKEN_REFRESH_MS = 9 * 60 * 1000;

export const SILENCE_BUFFER = new Int16Array(960).buffer;  /* 20 ms @ 48 kHz mono 16-bit */