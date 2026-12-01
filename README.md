### Branch: `feature/v2-1-improvements` (based on `production-code-v2`). See [BRANCHES.md](file:///d:/AI_Recruiter_Assistant/algo-ai-interviewer-step2-custom-UI/BRANCHES.md).
# Algo AI-Based Recruiting — Step 2 (Custom UI)

An AI-driven interview platform: a candidate is interviewed by an interactive **AI Bot** (static bot image + live chat transcript — **no video avatar**) powered by Azure Text-to-Speech (audio-only) and Azure OpenAI, with real-time speech recognition, candidate video proctoring, automated scoring, and instant PDF report generation for HR. The backend is Flask; the frontend is a modern React + Vite application featuring a responsive bot UI, Web Audio API synthesis, and comprehensive anti-cheating & integrity monitoring.

> [!IMPORTANT]
> **Key Changes in this Branch (`feature/v2-1-improvements` vs `production-code-v2`):**
> - **🤖 Avatar Removed → Static Bot Image UI**: The live Azure WebRTC talking video avatar (`AvatarPanel.jsx`, `avatarSession.js`) has been **completely removed**. In its place is a new **BotPanel** (`BotPanel.jsx`) that displays a static AI interviewer image (`bot.jpg`) with animated pulse rings, mic-level waveforms, and dynamic state badges (Speaking, Listening, Thinking, Ready). The candidate no longer sees a rendered video avatar — instead they see a clean, chatbot-style interface with the bot image and a live scrolling transcript.
> - **🔊 Audio-Only Inworld TTS (No WebRTC)**: Speech synthesis is handled by a lightweight Web Audio API player (`ttsPlayer.js`) using Inworld TTS — **no WebRTC video connection, no ICE relay setup, no avatar rendering**. Azure Speech remains an optional fallback.
> - **💬 Integrated Live Subtitles**: Real-time spoken transcript of both the AI questions and candidate responses is rendered directly inside the BotPanel, replacing the separate subtitle overlay.
> - **📦 Staged & Direct SAS Video Uploads**: Video recordings support staged 1 MB block uploads (`/api/uploadRecordingBlock`, `/api/completeRecording`) and direct browser-to-blob SAS uploads (`/api/getRecordingSasToken`), preventing memory spikes and timeouts.
> - **💰 Live LLM Cost Tracking**: In-memory and Cosmos-persisted token usage and USD cost monitoring per candidate session via `/api/costDashboard`.
> - **🛡️ Proctoring & UX Refinements**: Continuous camera integrity alerts are grouped to prevent duplicate penalties; proctoring interruptions are non-terminal; enhanced consent modal and IST timezone alignment.
>
> **Files Removed**: `AvatarPanel.jsx`, `avatarSession.js`, `LockOverlay.jsx`
> **Files Added**: `BotPanel.jsx`, `BotPanel.css`, `bot.jpg`, `ttsPlayer.js`, `cost_tracker.py`, `cost.py`, `docker-compose.yml`, `dockerhub.yml`

---

## Overview

- **Interactive AI Bot Interviewer (`BotPanel`)**: A bot-based visual interface featuring real-time audio waveforms, mic level meters, and state badges guides the candidate through the interview.
- **Inworld TTS and STT**: Inworld synthesizes interviewer questions and transcribes candidate answers in real time; Azure Speech remains an optional fallback provider.
- **Azure OpenAI**: Drives the conversational flow (contextual questions, silence nudges, candidate turns), and subsequently evaluates the full transcript against the job description to generate scores and hiring recommendations.
- **Live LLM Cost Tracking**: A cost-tracking proxy tracks token usage and calculates estimated USD costs across prompt and completion tokens.
- **Cosmos DB**: Stores candidate resumes, job descriptions (JDs), and structured post-interview evaluations.
- **Azure Blob Storage**: Stores interview transcripts, candidate video recordings (via staged block and direct SAS uploads), and generated evaluation PDF reports.
- **Anti-Cheating & Integrity Monitoring**: Real-time face detection, gaze tracking, multiple-person detection, fullscreen lockdown, tab switch detection, and connection health monitoring.
- **Automated Reporting & Notifications**: Once evaluation completes, a detailed ReportLab PDF report is generated and uploaded, and HR is notified via email and in-app alerts.

For the full request/response flow and architecture diagrams, see [`docs/KT/`](docs/KT/).

---

## Branch Changes & Comparison: V2.1 Improvements

Below is an overview of why and how this branch differs from the base branch (`production-code-v2`):

| Feature / Area | Base Branch (`production-code-v2`) | Current Branch (`feature/v2-1-improvements`) |
|---|---|---|
| **Interviewer UI** | WebRTC Talking Avatar (`AvatarPanel.jsx`) — a live AI-rendered video face | **Static bot image (`bot.jpg`) + BotPanel (`BotPanel.jsx`)** — clean chatbot-style UI with pulse rings, audio-reactive waveforms, and state badges. No video avatar rendering. |
| **Speech Playback** | Avatar WebRTC video/audio stream (requires ICE relay, high bandwidth) | **Audio-only Inworld TTS (`ttsPlayer.js`)** via Web Audio API with FIFO queue and pre-synthesis. Zero WebRTC overhead. |
| **Live Subtitles** | Separate subtitle overlay elements | **Unified live transcript** for both AI and candidate embedded directly in the BotPanel chat window. |
| **Video Uploads** | Single monolithic blob upload at session end | **Staged 1 MB block uploads** (`/api/uploadRecordingBlock`) and **direct blob SAS upload** (`/api/getRecordingSasToken`). |
| **LLM Cost Monitoring** | Untracked / unmonitored | **Live cost & token tracking** (`CostTrackedOpenAI`) exposed via `/api/costDashboard`. |
| **Proctoring Warnings** | Disruptive alerts / strict interruptions | **Non-terminal proctoring alerts** and grouped continuous camera flags. |
| **Timezone** | Mixed / UTC timestamps | **Indian Standard Time (IST)** across transcripts, logs, and evaluation reports. |
| **Docker & CI/CD** | Standard Dockerfile | Added `docker-compose.yml` and GitHub Actions Docker Hub workflow. |
| **Deleted Files** | — | `AvatarPanel.jsx`, `avatarSession.js`, `LockOverlay.jsx` |
| **New Files** | — | `BotPanel.jsx`, `BotPanel.css`, `bot.jpg`, `ttsPlayer.js`, `cost_tracker.py`, `cost.py`, `docker-compose.yml`, `dockerhub.yml` |

---

## Project Structure

```text
algo-ai-interviewer-step2-custom-UI/
├── backend/                              # Flask Backend Application
│   ├── app.py                            # App factory, SocketIO setup, and entry point
│   ├── config.py                         # Environment variables, cost proxy, and session config
│   ├── cosmos_db/                        # Azure Cosmos DB repositories and clients
│   │   ├── client.py                     # Lazy CosmosClient with retry and REST fallback
│   │   ├── combined.py                   # Combined resume + JD fetching logic
│   │   ├── containers.py                 # Cosmos container initialization
│   │   ├── evaluations.py                # CRUD repository for interview evaluations
│   │   ├── jobs.py                       # Repository for Job Descriptions (JDs)
│   │   ├── resumes.py                    # Repository for candidate resumes
│   │   └── users.py                      # Repository for user records
│   ├── routes/                           # Flask HTTP & WebSocket Blueprints
│   │   ├── cost.py                       # Live LLM cost dashboard endpoint (/api/costDashboard)
│   │   ├── avatar.py                     # Legacy avatar endpoints (retained for compatibility)
│   │   ├── debug.py                      # Liveness checks and debug data endpoints
│   │   └── interview/                    # Live interview session routes
│   │       ├── integrity.py              # Camera, tab-switching, and integrity violations
│   │       ├── interrupt.py              # Candidate speech interruption endpoints
│   │       ├── nudge.py                  # Candidate nudge, pause, and VAD analysis
│   │       ├── session.py                # Session polling, staged/SAS recording, transcript upload
│   │       ├── start.py                  # Session initialization & greeting generation
│   │       └── turn.py                   # Candidate response handling (SSE stream)
│   └── services/                         # Core Domain & Integration Services
│       ├── anti_cheating/                # Anti-cheating & proctoring monitors
│       │   ├── camera_integrity_manager.py # Face presence and camera stream validation
│       │   ├── reconnect_manager.py      # Session disconnection and resume recovery
│       │   ├── tab_switch_manager.py     # Tab switch & fullscreen breach tracker
│       │   └── violation_manager.py      # Aggregated violation logging and policy
│       ├── cost_tracker.py               # Live token usage and USD cost tracking proxy
│       ├── evaluation/                   # Post-interview AI scoring & report generation
│       │   ├── orchestrator.py           # Evaluation pipeline coordinator
│       │   ├── prompts.py                # Prompts for LLM scoring
│       │   ├── quality_checks.py         # Transcript sanity checks & answering metrics
│       │   ├── report/                   # PDF generation engine (ReportLab)
│       │   │   ├── helper.py             # PDF styling, tables, and integrity breakdown
│       │   │   └── pdf_report.py         # Main PDF report builder & scoring summary
│       │   └── scoring/                  # Technical & soft skills evaluation
│       │       ├── soft_skills_scoring.py# Communication & behavior scoring via LLM
│       │       └── technical_scoring.py  # Domain skills scoring against JD
│       ├── interview_session/            # Live interview orchestrator & state machine
│       │   ├── phase_manager.py          # State transitions across interview stages
│       │   ├── phases_config.py          # Phase definitions and duration allocations
│       │   ├── prompts.py                # System prompt templates & silence nudges
│       │   ├── response_generation.py    # OpenAI streaming generator for questions
│       │   ├── session_factory.py        # In-memory session state initialization
│       │   ├── speech_analysis.py        # Semantic VAD and interrupt detection
│       │   └── transcription.py          # Real-time turn persistence & autosave
│       ├── blob_storage.py               # Azure Blob Storage (staged blocks, SAS tokens, PDFs)
│       ├── email_service.py              # HR notification emails via SMTP
│       ├── notification_service.py       # In-app notifications in Cosmos DB
│       ├── speech_service.py             # Azure Speech fallback & ICE token helpers
│       ├── inworld_stt.py                # Inworld streaming STT over Socket.IO
│       └── vad_service.py                # Silero Voice Activity Detection over Socket.IO
│
├── frontend/                             # Frontend Application
│   └── app/                              # React + Vite Application
│       ├── public/                       # Static assets served as-is
│       │   ├── mediapipe/                # MediaPipe vision WASM bundles
│       │   ├── models/                   # Face landmark detector model (.task)
│       │   └── vad-processor.js          # AudioWorklet processor for VAD
│       ├── src/                          # Application source code
│       │   ├── assets/                   # Static images & graphics
│       │   │   └── bot.jpg               # AI Interviewer bot avatar visual
│       │   ├── api/                      # Backend API client integration
│       │   │   └── interviewApi.js       # Endpoints client (session, staged blocks, SAS, VAD)
│       │   ├── components/               # Modular UI Components
│       │   │   ├── BotPanel.jsx          # AI Bot visual, pulse rings, waveform, status badges
│       │   │   ├── BotPanel.css          # Styling & animations for BotPanel
│       │   │   ├── CameraPreview.jsx     # Candidate camera feed & proctoring canvas
│       │   │   ├── CandidatePipVideo.jsx # Candidate picture-in-picture video component
│       │   │   ├── CandidateIdForm.jsx   # Candidate login and session start form
│       │   │   ├── ConsentModal.jsx      # Permissions, lockdown policy, and consent prompt
│       │   │   ├── EndInterviewButton.jsx# Manual interview termination control
│       │   │   ├── IntegrityWarningBanner.jsx # Non-terminal violation warning banner
│       │   │   ├── InterviewEndedScreen.jsx  # Completion confirmation screen
│       │   │   ├── PhaseProgressBar.jsx  # Visual progress across interview phases
│       │   │   ├── ReconnectToast.jsx    # Network reconnect notification toast
│       │   │   ├── RecordingBadge.jsx    # Live recording indicator
│       │   │   ├── SetupScreen.jsx       # Camera/mic permissions & pre-flight check
│       │   │   ├── SubtitleDisplay.jsx   # Live speaker transcription subtitle component
│       │   │   ├── Timer.jsx             # Interview elapsed time counter
│       │   │   ├── TopBar.jsx            # Header bar with session phase and status
│       │   │   └── WarnToast.jsx         # Proctoring warning toast
│       │   ├── engine/                   # Logic engines & state controllers
│       │   │   ├── audioPipeline.js      # Microphone capture & VAD processing
│       │   │   ├── constants.js          # Client timing and threshold constants
│       │   │   ├── deviceChecker.js      # Camera & microphone hardware detection
│       │   │   ├── integrityMonitor.js   # MediaPipe face tracking & proctoring checks
│       │   │   ├── InterviewEngine.js    # Master interview coordinator & state machine
│       │   │   ├── mediaRecorderModule.js# Video recording, block staging, and direct SAS upload
│       │   │   ├── silenceWatch.js       # Silence detection & nudge trigger
│       │   │   ├── sseStream.js          # Server-Sent Events response consumer
│       │       │   ├── sttRecognizer.js      # Inworld streaming STT / Azure fallback
│       │   │   ├── tabLockdown.js        # Fullscreen enforcement & blur detection
│       │   │   └── ttsPlayer.js          # Web Audio API audio-only Inworld TTS player
│       │   ├── hooks/                    # Custom React hooks (useInterviewEngine)
│       │   ├── App.jsx                   # Main layout and screen router
│       │   ├── interview.css             # Comprehensive design system & styles
│       │   └── main.jsx                  # React application entry point
│       ├── index.html                    # Vite HTML entry point
│       ├── package.json                  # Node.js dependencies and scripts
│       └── vite.config.js                # Vite build config with backend proxy
│
├── tests/                                # Automated Test Suite (Pytest)
│   ├── conftest.py                       # Test fixtures and dummy Azure configs
│   ├── test_config.py                    # Environment and configuration tests
│   ├── test_evaluation_integrity_report.py # Integrity reporting tests
│   ├── test_evaluator.py                 # Evaluation pipeline tests
│   ├── test_interview_session.py         # Live session state machine tests
│   ├── test_prompts.py                   # System prompt rendering tests
│   ├── test_resume_flow.py               # Resume loading and formatting tests
│   ├── test_routes.py                    # HTTP API routing smoke tests
│   └── test_tab_switch_flow.py           # Anti-cheating tab switch tests
│
├── docs/                                 # Knowledge Transfer & Architecture
│   └── KT/                               # Flow diagrams, refactoring guides, audits
│
├── .github/workflows/dockerhub.yml       # Docker Hub automated build & push workflow
├── docker-compose.yml                    # Docker Compose orchestration configuration
├── .env.example                          # Environment variables template
├── Dockerfile                            # Production container definition
├── pyproject.toml                        # Ruff and pytest configuration
├── requirements.txt                      # Python dependencies
├── BRANCHES.md                           # Branch guide and reference
└── README.md                             # Project documentation
```

---

## Prerequisites

- Python 3.10+ (Docker uses 3.10-slim; 3.10–3.13 works locally)
- Node.js 18+ and npm
- pip
- An Azure subscription with:
  - **Azure Cognitive Services Speech** (for candidate STT and audio-only TTS)
  - **Azure OpenAI** (a chat-completions deployment, e.g. `gpt-4o` or `gpt-4o-mini`)
  - **Azure Cosmos DB** (SQL API)
  - **Azure Blob Storage** (for interview transcripts, recordings, and PDF reports)
- (Optional) a Gmail account for HR notification emails

---

## Environment Variables

Copy `backend/.env.example` to `backend/.env` (never committed) and fill in the required service credentials. Inworld is the default STT/TTS provider:

| Variable | Required | Default | Used for |
|---|---|---|---|
| `STT_PROVIDER` / `TTS_PROVIDER` | No | `inworld` | Speech providers (`inworld` or `azure`) |
| `INWORLD_API_KEY` | Yes for Inworld | — | Complete Base64 credential copied from the Inworld Portal; use as-is, do not encode again |
| `INWORLD_STT_URL` | No | Inworld streaming STT URL | Inworld bidirectional streaming endpoint |
| `INWORLD_TTS_URL` | No | Inworld TTS URL | Inworld synchronous TTS endpoint |
| `INWORLD_TTS_MODEL` | No | `inworld-tts-2-flash` | Inworld TTS model |
| `INWORLD_TTS_VOICE_ID` | Yes for Inworld TTS | — | Inworld voice ID (not an Azure voice name) |
| `SPEECH_KEY` | Yes for Azure fallback | — | Azure Speech credentials |
| `SPEECH_REGION` | No | `eastus` | Azure Speech region |
| `TTS_VOICE` | No | `en-US-JennyMultilingualNeural` | Azure Speech voice; Inworld uses `INWORLD_TTS_VOICE_ID` |
| `AVATAR_CHARACTER` | No | — | *(Deprecated/Optional)* Legacy avatar character name |
| `AVATAR_STYLE` | No | — | *(Deprecated/Optional)* Legacy avatar style |
| `AZURE_OPENAI_CHAT_ENDPOINT` | Yes | — | Azure OpenAI resource endpoint |
| `AZURE_OPENAI_CHAT_KEY` | Yes | — | Azure OpenAI API key |
| `AZURE_OPENAI_CHAT_DEPLOYMENT` | Yes | — | Chat-completions deployment name |
| `TEMPERATURE` | No | `0.7` | LLM sampling temperature (evaluation calls) |
| `MAX_TOKENS` | No | `2000` | Max tokens per evaluation LLM call |
| `COSMOS_ENDPOINT` | Yes | — | Cosmos DB account URI |
| `COSMOS_KEY` | Yes | — | Cosmos DB primary key |
| `COSMOS_DATABASE_NAME` | Yes | — | Cosmos database name |
| `COSMOS_CONTAINER` | No | `users` | Users container name |
| `COSMOS_RESUME_CONTAINER` | No | `resumes` | Resumes container name |
| `COSMOS_JD_CONTAINER` | No | `jobdescriptions` | Job descriptions container name |
| `COSMOS_EVALUATIONS_CONTAINER` | No | `evaluations` | Evaluations container name |
| `AZURE_BLOB_CONNECTION_STRING` | One of these two | — | Blob Storage connection string |
| `AZURE_BLOB_ACCOUNT_NAME` / `AZURE_BLOB_ACCOUNT_KEY` | (or this pair) | — | Blob Storage account credentials (needed for SAS token generation) |
| `AZURE_INTERVIEW_CONTAINER` | No | `algo-interview-files` | Container for transcripts and recordings |
| `AZURE_BLOB_EVALUATIONS_CONTAINER` | No | `algo-evaluations` | Container for generated PDF evaluation reports |
| `PDF_OUTPUT_DIR` | No | `reports` | Local scratch directory for generated PDFs before upload |
| `HR_EMAIL` | No | `""` | HR notification recipient |
| `EMAIL_SENDER` / `EMAIL_SENDER_PASSWORD` | No | `""` | Gmail SMTP sender credentials |
| `EMAIL_RECEIVER` | No | `""` | Fallback email recipient |
| `FLASK_SECRET_KEY` | **Yes in production** | `dev-secret-change-me` | Flask session secret — set explicitly before deploying |
| `CORS_ALLOW_ORIGIN` | No | `*` (reflects request origin) | Restrict CORS to a specific origin |

Use an Inworld voice ID in `INWORLD_TTS_VOICE_ID` and in any candidate-specific voice settings stored in Cosmos DB. To use Azure Speech instead, set `STT_PROVIDER=azure` and/or `TTS_PROVIDER=azure`, then configure `SPEECH_KEY` and `SPEECH_REGION`.

---

## Installation

### 1. Backend setup
```bash
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS/Linux

pip install -r requirements.txt
```

### 2. Frontend setup
```bash
cd frontend/app
npm install
cd ../..
```

---

## Run Locally

Running the application locally requires two terminals (one for the Flask backend and one for the React/Vite frontend):

### Terminal 1 — Backend (Flask)
```bash
cd backend
python app.py
```
- Backend starts at **`http://localhost:5000`**.
- Startup diagnostics in the console will flag any missing Azure Speech/Cosmos/OpenAI configuration.

### Terminal 2 — Frontend (React + Vite)
```bash
cd frontend/app
npm run dev
```
- Vite dev server starts at **`http://localhost:5173`**.
- Open **`http://localhost:5173`** in your browser to access the interview UI.
- Requests to `/api`, `/socket.io`, and `/vad` are automatically proxied to Flask on port 5000.

### Useful Endpoints:
- **Interview UI (Vite Dev Server)**: http://localhost:5173/
- **Healthcheck**: http://localhost:5000/api/healthcheck
- **Live LLM Cost Dashboard**: http://localhost:5000/api/costDashboard?minutes=60
- **List resume IDs** (dev only): http://localhost:5000/api/debug/resumes
- **List JD IDs** (dev only): http://localhost:5000/api/debug/jds

Start an interview by POSTing a resume ID:
```bash
curl -X POST http://localhost:5000/api/startInterview \
  -H "Content-Type: application/json" \
  -d '{"resume_id": "<a resume id from /api/debug/resumes>"}'
```

---

## Run with Docker

### Option 1: Docker Compose (Recommended)
You can start the application using `docker-compose.yml`:
```bash
docker compose up --build
```
This builds the multi-stage Docker container and launches the app on port **5000**.

### Option 2: Docker Build & Run
The Docker image builds the React/Vite frontend and serves it through Flask on port **5000**:
```bash
docker build -t algo-interviewer .
docker run --rm --name algo-interviewer \
  --env-file backend/.env \
  -p 5000:5000 \
  algo-interviewer
```

Open **http://localhost:5000**. The same port serves the interview UI, API, Socket.IO, and Silero VAD WebSocket.

---

## Key API Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Serves the React interview UI |
| `GET` | `/api/config` | Client-side timing and threshold configuration |
| `GET` | `/api/getSpeechToken` | Azure Speech token (only used when Azure is selected) |
| `POST` | `/api/startInterview` | Fetches resume + JD, initializes session, returns greeting |
| `POST` | `/api/userResponseStream` | Streams candidate's spoken response and yields next AI question (SSE) |
| `GET` | `/api/sessionStatus` | Polled by the client every 5s for session state and phase |
| `POST` | `/api/saveTranscription` | Real-time / periodic transcript autosave (marks session inactive on final) |
| `POST` | `/api/uploadRecordingBlock` | Stages a 1MB chunked candidate recording block in Azure Blob Storage |
| `POST` | `/api/completeRecording` | Commits staged recording blocks into a finalized WebM blob |
| `POST` | `/api/getRecordingSasToken` | Generates a scoped SAS token for direct browser-to-blob video uploads |
| `GET` | `/api/costDashboard` | Live LLM token usage and estimated USD costs for the last N minutes |
| `POST` | `/api/finalizeInterview` | Ends the session; triggers background evaluation and PDF generation |
| `GET` | `/api/healthcheck` | Liveness and configuration check |
| `GET` | `/api/getIceToken` | *(Legacy)* WebRTC ICE relay token for avatar |
| `POST` | `/api/connectAvatar` | *(Legacy)* Avatar client registration |

Full route definitions: `backend/routes/cost.py`, `backend/routes/interview/`, and `backend/routes/debug.py`.

---

## How Evaluation Works

Once `/api/finalizeInterview` is called, a background thread runs `services.evaluation.evaluate_candidate()`:

1. **Re-fetches Context**: Loads candidate resume and Job Description from Cosmos DB (`backend/cosmos_db/combined.py`).
2. **Quality Checks**: Assesses interview length, answering metrics, and audio/transcript sanity.
3. **Scoring via Azure OpenAI**: Groups JD into technical categories and evaluates both technical and soft skills (`services/evaluation/scoring/`).
4. **Hiring Recommendation**: Generates an executive summary and final hiring recommendation.
5. **PDF Report Generation**: Builds a comprehensive evaluation PDF report including an integrity breakdown (`services/evaluation/report/`) and uploads it to Azure Blob Storage.
6. **Data Persistence**: Stores evaluation results in Cosmos DB and marks the candidate resume status as `completed`.
7. **Notifications**: Sends notification emails to HR and registers in-app Cosmos DB notifications.

---

## Testing

```bash
pip install pytest ruff

# Backend unit tests (dummy credentials only, no live Azure calls)
pytest -q

# Linting
ruff check backend tests
```

CI (`.github/workflows/dockerhub.yml`) automatically builds and pushes the Docker container to Docker Hub on push.
