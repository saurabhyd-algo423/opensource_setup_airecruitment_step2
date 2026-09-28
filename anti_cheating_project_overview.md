# Anti-Cheating Features — Project Overview
### AI-Based Recruitment Platform | Interview Integrity System

> **Targeting:** Data Scientist / AI Engineer roles  
> **Branch:** `anti-cheating-features` | **Stack:** Python (Flask) · JavaScript (React/Vite) · Azure AI Services · MediaPipe

---

## 1. Problem / Goal — What This Solves & Why It Matters

Traditional online interviews are easy to game. Candidates can switch browser tabs to look up answers, receive coaching from someone off-screen, use a second device, or simply walk away and reconnect later. For a company running automated AI-driven interviews at scale, these integrity gaps undermine the quality signal that the AI evaluation produces.

**The goal:** Build a robust, multi-layer integrity system embedded directly into an AI interview platform (powered by Azure Speech, Azure OpenAI, and a live talking avatar) that:

- Detects and escalates dishonest behaviour automatically.
- Auto-terminates sessions that cross configurable violation thresholds.
- Records every suspicious event with precise timestamps and interview-phase context for recruiter review.
- Reduces false positives that could penalise honest candidates (e.g., blinking, a brief glance away, or momentary focus loss).

This matters because it protects the quality of hiring decisions made by the AI system and gives recruiters evidence they can review alongside automated interview results.

---

## 2. My Role — What I Specifically Did & Decided

I designed and implemented the anti-cheating subsystem on the `anti-cheating-features` branch. My responsibilities included:

- **Architecture decisions:** Designed the modular, event-driven pattern where each integrity concern (camera, tab-switch, reconnect) is isolated in its own manager module, all feeding into a shared `violation_manager.py` with a unified `integrity_log` on the session state.
- **Frontend engineering:** Built all four client-side monitoring modules (`integrityMonitor.js`, `tabLockdown.js`, `audioPipeline.js`, `deviceChecker.js`) as composable "engine plugins" that attach to the central `InterviewEngine.js` — no direct DOM manipulation, all state driven through `setSnapshot()`.
- **Backend engineering:** Built `tab_switch_manager.py`, `reconnect_manager.py`, `camera_integrity_manager.py`, and `violation_manager.py` in `backend/services/anti_cheating/` with clean separation of concerns.
- **Policy design:** Defined the escalation rules — 2 permitted reconnects followed by a hard stop, 3 tab-switch violations followed by auto-termination, configurable via environment variables.
- **False-positive mitigation:** Designed debounce (2s), cooldown (1.5s), and startup-grace (1.5s) windows to reduce penalties from transient browser or operating-system events.
- **Integrity report:** Designed the `integrity_log` schema that surfaces in the post-interview evaluation PDF for HR review — every event is timestamped, phase-tagged, and categorised.

---

## 3. Tools & Tech Used

| Category | Technology |
|---|---|
| **Backend language** | Python 3.x |
| **Backend framework** | Flask (with Flask-SocketIO for WebSocket/VAD) |
| **Frontend language** | JavaScript (ES Modules) |
| **Frontend framework** | React + Vite |
| **AI / Speech** | Azure Speech SDK (STT + TTS + WebRTC Avatar) |
| **AI / LLM** | Azure OpenAI (GPT-4 deployment) |
| **Computer Vision** | MediaPipe Face Landmarker (WASM + GPU delegate) |
| **Voice Activity Detection** | Silero VAD (server-side, via SocketIO) + Web Audio API (AudioWorklet) |
| **Database** | Azure Cosmos DB |
| **File Storage** | Azure Blob Storage |
| **Session management** | In-memory Python dict with threading.Lock (thread-safe) |
| **Deployment** | Docker / Azure (as per Dockerfile in repo) |

---

## 4. Approach — How I Built It, Step by Step

### Step 1: Define the Threat Model
I first categorised the types of cheating attempts this platform could face and mapped each to a detectable browser or server-side signal:

| Threat | Signal Detected |
|---|---|
| Looking up answers on another tab | `visibilitychange` / `blur` / `fullscreenchange` |
| Coaching from a person off-screen | MediaPipe `multiple_faces` detection |
| Candidate not present / camera blocked | MediaPipe `no_face` + sustained duration |
| Looking at notes or a second screen | Head-pose yaw angle from Face Landmarker matrix |
| Rejoining interview on a second device | Session `active_connection_id` conflict check |
| Abandoning and rejoining after looking up answers | Reconnect count cap + grace window expiry |

---

### Step 2: Build the Backend Integrity Layer
I created `backend/services/anti_cheating/` with four focused modules:

**`violation_manager.py`** — The shared core:
- `find_active_session_for_candidate()` — thread-safe session lookup by `resume_id` or `session_id`.
- `record_violation()` — appends flags to `state['flags']`, triggers `auto_save_session()` (checkpointing), and spawns a background evaluation thread for terminal events.
- `record_integrity_event()` — appends a timestamped, phase-tagged event to `state['integrity_log']` (the unified audit trail).

**`tab_switch_manager.py`** — Tab-switch / focus-loss violations:
- Increments `state['tab_switch_count']` on each backend-confirmed violation.
- Issues `TAB_SWITCH_WARNING_1` / `TAB_SWITCH_WARNING_2` flags for strikes 1 and 2 (session continues).
- Issues `HARD_STOP_TAB_SWITCH_CAP_EXCEEDED` on strike 3 → marks session `active=False`, triggers evaluation.
- Supports `terminal_override` for grace-window expiry and candidate-initiated exit.

**`reconnect_manager.py`** — Session resume-in-place:
- Checks for **second-device conflict**: if `active_connection_id` differs and the connection was alive within the ping timeout (15s) → HTTP 409.
- Checks **grace window**: if disconnection exceeded `RECONNECT_GRACE_WINDOW_MINUTES` (default: 3) → HTTP 403, session auto-finalised.
- Checks **reconnect cap**: if `reconnect_count > FREE_RECONNECT_CAP` (default: 2) → HTTP 403, session auto-finalised.
- **Timer freeze**: offsets `interview_start` by the disconnection duration so the candidate's elapsed time is accurate.

**`camera_integrity_manager.py`** — Camera flags:
- Purely a data-recording layer; records `no_face`, `multiple_faces`, `gaze_away`, `tab_switched_away` events.
- Never terminates the session — camera flags are advisory, surfaced in the HR report for manual review.

---

### Step 3: Build the Frontend Monitoring Layer

**`integrityMonitor.js`** — MediaPipe camera surveillance:
- Loads `face_landmarker.task` (self-hosted, not CDN) with GPU delegate, falls back to CPU on managed/VDI machines.
- Runs a 300ms detection loop (`setInterval`), accumulating `noFaceMs`, `multiFaceMs`, `awayMs` counters.
- Flags only when the condition **holds for a sustained threshold** (e.g., 5+ seconds of no face), not on single bad frames.
- Head-pose yaw derived from the 4×4 facial transformation matrix (`atan2` approximation — sufficient for threshold-based detection).
- Fires `engine.api.integrityFlag()` (backend) and `engine.setSnapshot()` (on-screen warning banner) on each flag, with a cooldown to avoid spamming.

**`tabLockdown.js`** — Fullscreen + focus enforcement:
- Listens to `fullscreenchange`, `visibilitychange`, `blur`, `focus`, `resize`, `keydown`, `contextmenu`.
- **2s debounce** on blur/visibility events — so a momentary Alt+Tab or task-switcher animation doesn't count.
- **1.5s cooldown** — one OS action fires multiple browser events (blur + visibility); cooldown prevents double-counting.
- **1.5s startup grace** — transient blur/resize right after entering fullscreen is ignored.
- Violation 1 & 2: shows a persistent toast with a live **2-minute Grace Window countdown** (progress bar + timer).
- Violation 3 or grace window expiry: calls `engine.api.reportViolation()` then `onAutoEnd()` callback.
- Blocks: `Ctrl+C/V/X/A`, `F12`, `Ctrl+Shift+I/J/C`, `Ctrl+U` (view source), `Ctrl+P`, `F11`, right-click — using `keydown` and `contextmenu` intercepts.
- OS desktop notifications (`Notification API`) with a 30s re-notify to pull the candidate back.
- **Backend double-validation**: the backend independently tracks violation count; a `403` response from the backend forces client-side termination even if client state is tampered.

**`audioPipeline.js`** — Audio integrity:
- Builds the mic capture chain: `getUserMedia` → highpass filter → dynamics compressor → AudioWorklet (`vad-processor.js`).
- Forks the audio: PCM frames → Azure STT push-stream; downsampled VAD frames → server-side Silero VAD via SocketIO.
- Silero `vad_result` events cancel the silence-watch grace timer the instant real speech resumes (~32ms latency), well before Azure STT finalises a phrase.
- Prosody cue: rising pitch contour (`prosody_hold` flag) extends the hold timer so natural sentence-internal pauses aren't misclassified as turn-end.

---

### Step 4: Wire Up to the Evaluation Report
The `integrity_log` accumulated on the session state is included in the post-interview evaluation PDF generated by `services/evaluation/report/pdf_report.py`. Each event in the log carries:
- `type` (tab_switch / reconnect / camera_no_face / camera_multiple_faces / camera_gaze_away / auto_end)
- `timestamp` (wall clock, HH:MM:SS)
- `elapsed_formatted` (time into the interview, MM:SS)
- `phase` (which of the 9 interview phases was active)
- `duration_ms` (for sustained camera events)
- `terminal_reason` (if the session was auto-ended)

This gives recruiters a full, chronological audit trail alongside the AI's technical and soft-skills scoring.

---

## 5. Challenges & Solutions

### Challenge 1: One OS action fires multiple browser events
**Problem:** Pressing Alt+Tab fires both `blur` and `visibilitychange` simultaneously, which would double-count one violation as two.

**Solution:** Added a 1.5s **cooldown window** (`lastViolationAt` timestamp). Any violation that arrives within 1.5s of the previous one is discarded as a duplicate from the same physical action.

---

### Challenge 2: Accidental/brief focus loss (blinking away, desktop notification popups)
**Problem:** Candidates briefly lose focus when an OS notification pops up, or during the fullscreen entry animation. Penalising this creates false positives and erodes trust.

**Solution:**
- **2s debounce**: the violation is only recorded if the focus/visibility stays lost for 2 full seconds.
- **1.5s startup grace**: events in the first 1.5s after entering fullscreen are ignored to absorb the animation artifact.

---

### Challenge 3: Fullscreen detection on different browsers & hardware
**Problem:** Entering fullscreen triggers a brief visual transition that fires spurious `resize` events on Windows, and some managed/VDI machines block the Fullscreen API entirely.

**Solution:**
- Startup grace period absorbs the resize noise.
- `try/catch` on `requestFullscreen()` — if the API is blocked, monitoring still runs with a reduced fullscreen assumption and the Grace Window toast is shown immediately.
- GPU fallback in MediaPipe: `GPU` delegate first, `CPU` fallback for machines with no WebGL2.

---

### Challenge 4: Reconnect opens a new session instead of resuming
**Problem:** A page refresh or network drop would start a completely new session, losing interview progress and preventing timer accuracy.

**Solution:** Designed the **Session Resume-in-Place** pattern in `reconnect_manager.py`. Every session stores the candidate's `resume_id` and `active_connection_id`. On reconnect, the backend finds the existing in-memory session, validates the connection ID and grace window, adjusts `interview_start` by the disconnection duration (timer freeze), and returns the last AI statement so the avatar can greet the candidate back.

---

### Challenge 5: Silero VAD latency vs. Azure STT phrase finalisation
**Problem:** Azure STT takes ~800–1800ms to emit a "phrase recognized" event. Using only STT to decide when the candidate has stopped speaking caused premature turn submissions during natural mid-sentence pauses.

**Solution:** Added server-side Silero VAD (32ms window resolution) over a SocketIO connection. `is_speech=True` events cancel the silence-watch grace timer immediately, well before Azure STT finalises. A `prosody_hold` signal (rising pitch + non-fading energy) additionally extends the hold to handle sentence-internal pauses naturally.

---

### Challenge 6: Preventing backend bypass
**Problem:** A technically sophisticated candidate could manipulate the browser console to suppress client-side violation reporting.

**Solution:** The backend tracks violations **independently** in server-side session state. If the frontend fails to call the violation endpoint, the backend still has the count from previous reports. Additionally, the backend returns HTTP 403 when caps are exceeded, and the client is programmed to trigger auto-termination on a 403 response — so the session ends regardless of whether the client's violation counter was tampered with.

---

## 6. Results / Impact

- **Broad integrity coverage:** 4 distinct monitoring layers (camera, tab/focus, reconnect, audio) operating through the shared interview engine.
- **False-positive reduction:** Sustained-duration thresholds, debounce, cooldown, and startup grace windows reduce the chance that normal behaviour such as a brief glance, notification, or VDI startup delay is treated as a violation.
- **Automated enforcement:** Sessions auto-terminate without any recruiter intervention when policy thresholds are crossed, and evaluation is triggered immediately in a background thread.
- **Full audit trail:** Every integrity event is phase-tagged and timestamp-stamped and appears in the generated PDF report, enabling recruiters to review borderline cases rather than blindly trust a binary flag.
- **Configurable policy:** All thresholds (`TAB_SWITCH_CAP`, `FREE_RECONNECT_CAP`, `RECONNECT_GRACE_WINDOW_MINUTES`, `CONNECTION_PING_TIMEOUT_SECONDS`) are environment-variable-driven, so policy can be tightened or relaxed per deployment without code changes.
- **Dual-validation (client + server):** The backend independently validates caps, so enforcement does not depend only on a browser-maintained counter.

### Evidence and Scope

The backend integrity flow is covered by automated tests in `tests/test_tab_switch_flow.py`. These tests verify warning behavior for the first two tab-switch violations, HTTP 403 termination at the configured cap, independent reconnect and tab-switch counters, the unified chronological integrity log, and terminal cases such as candidate exit and lockdown grace-window expiry.

The camera monitor is intentionally advisory: it records sustained no-face, multiple-face, and gaze-away events for recruiter review but does not terminate an interview by itself. Tab-lockdown and reconnect policies are the enforcement paths.

---

## 7. Key Learnings

- **Browser event model nuances:** Learned that a single OS action (Alt+Tab) fires 2–3 browser events simultaneously, and that `Ctrl+Tab` cannot be reliably prevented by web pages due to browser security policy. Designing around platform limitations rather than against them is a key skill.
- **Sustained-duration pattern over instantaneous signals:** Integrity monitoring is only trustworthy when it distinguishes sustained anomalies from momentary noise. This "accumulate-until-threshold" pattern (used in both `integrityMonitor.js` and `silenceWatch.js`) is robust and reusable.
- **MediaPipe at the edge:** Running a face detection model (GPU → CPU fallback) entirely in the browser with self-hosted WASM assets — avoiding third-party CDN dependencies and ensuring no video ever leaves the browser — is both a privacy win and a latency win.
- **Modular engine architecture:** Composing the `InterviewEngine` from small, single-responsibility plugin modules (`attachTabLockdown`, `attachIntegrityMonitor`, `attachAudioPipeline`) rather than a monolithic class made each feature independently testable and the overall system far easier to extend.
- **Thread-safe in-memory session management:** Working with Python's `threading.Lock` pattern for concurrent session access reinforced safe multi-threaded state management skills.
- **The value of dual validation:** Any security-relevant enforcement must exist on both the client (for UX responsiveness) and the server (for tamper resistance). Client-only enforcement is trivially bypassed.

---

---

# Reuse Sections

## A — STAR Format (Interview Answers)

**Situation:** I was working on an AI-powered recruitment platform that used Azure Speech, Azure OpenAI, and a live talking avatar to conduct automated technical interviews. The platform lacked any mechanism to detect or prevent cheating, which undermined the reliability of the AI's scoring.

**Task:** I was tasked with designing and implementing a complete interview integrity system from scratch — covering camera monitoring, tab/focus enforcement, session reconnection security, and audio VAD integrity — while reducing false positives that could harm honest candidates.

**Action:**
- Designed a modular anti-cheating architecture with 4 independent monitoring layers: browser-based MediaPipe face detection, fullscreen/tab-switch enforcement with debounce and cooldown windows, a session-resume-in-place reconnect manager, and server-side Silero VAD for audio integrity.
- Built the backend violation management system (`violation_manager.py`) to track all events server-side independently of the client, preventing bypass via browser console manipulation.
- Implemented dual-validation: the backend auto-terminates sessions and triggers AI evaluation on a background thread when any hard-stop cap is exceeded, regardless of the client's state.
- Designed the integrity log schema so every event is timestamped, phase-tagged, and included in the post-interview PDF report for recruiter review.

**Result:** Delivered an implemented and tested integrity system with configurable enforcement policy, automatic session termination for confirmed policy violations, a phase-aware audit trail, and resilient session handling through session resume-in-place.

---

## B — LinkedIn Post (Achievement-Focused)

**Built an AI interview integrity system to improve trust in automated hiring decisions.**

I recently engineered the anti-cheating module for an AI recruitment platform — the kind of system that runs automated interviews using Azure Speech, Azure OpenAI, and a talking avatar.

The system combines:

📸 **MediaPipe Face Landmarker** (running fully in-browser on GPU/CPU fallback) detects: no face, multiple faces, and sustained gaze-away — but only after a sustained threshold, so a blink or a thinking glance never triggers a flag.

🔁 **Tab/focus enforcement** using fullscreenchange + visibilitychange + blur events with debounce (2s), cooldown (1.5s), and startup-grace (1.5s) windows that reduce duplicate or transient signals caused by OS animations and notification popups.

🔄 **Session Resume-in-Place** — if a candidate's connection drops, the server freezes the interview timer, tracks reconnect count, detects second-device attempts (HTTP 409), and auto-submits after a configurable grace window.

🎙️ **Silero VAD** (server-side, 32ms windows) + prosody cues to avoid cutting off candidates mid-sentence.

Every event lands in a timestamped, phase-tagged integrity log that appears in the AI-generated evaluation PDF — so recruiters always have a full audit trail, not just a binary flag.

The system auto-terminates sessions when configured enforcement limits are reached and triggers evaluation in the background, reducing recruiter intervention for clear policy violations.

#AIEngineering #MLEngineering #RecruitingTech #Azure #MediaPipe #Python #JavaScript

---

## C — Resume / Naukri Bullet Points

- **Designed and implemented a multi-layer AI interview integrity system** for an Azure-based recruitment platform, covering camera surveillance, fullscreen/tab-switch enforcement, session reconnect security, and audio VAD integrity.
- **Built browser-based face monitoring** using MediaPipe Face Landmarker (GPU/CPU fallback, self-hosted WASM) to detect sustained no-face, multiple-face, and gaze-away anomalies while filtering brief, transient conditions.
- **Engineered fullscreen lockdown module** (JavaScript) with 2s debounce, 1.5s cooldown, and 1.5s startup-grace windows; blocked DevTools/copy/paste shortcuts; implemented 2-minute grace-window countdown UI with OS desktop notifications.
- **Developed Session Resume-in-Place** (Python/Flask) with second-device conflict detection (HTTP 409), reconnect grace-window expiry (HTTP 403), timer freeze, and configurable hard-stop cap — addressing session abandonment and re-entry risks.
- **Integrated server-side Silero VAD** (32ms resolution) over SocketIO with prosody-hold cue to prevent premature turn submission during natural speech pauses.
- **Implemented dual-validation enforcement**: backend independently tracks all violation counts server-side; HTTP 403 responses trigger client-side session auto-termination, making client-side tampering insufficient to bypass policy.
- **Designed unified integrity log schema** (timestamped, interview-phase-tagged) surfaced in AI-generated PDF evaluation reports for recruiter audit and false-positive review.
- **Achieved fully configurable enforcement policy** via environment variables (`TAB_SWITCH_CAP`, `FREE_RECONNECT_CAP`, `RECONNECT_GRACE_WINDOW_MINUTES`) with zero code changes required for deployment-level policy adjustments.
