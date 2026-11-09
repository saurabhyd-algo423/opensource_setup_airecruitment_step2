### Branch: production-code-v2. V2 production code (React frontend + anti-cheating). Deployed on Azure. See BRANCHES.md.
# Algo AI-Based Recruiting — Step 2 (Custom UI)

An AI-driven interview platform: a candidate talks to a live, AI-generated
avatar over WebRTC, the interview is scored automatically once it ends, and
HR gets a PDF report plus a notification. Backend is Flask; the frontend is
a modern React + Vite application (with real-time anti-cheating and integrity monitoring).

## Overview

- A talking avatar (Azure TTS Avatar) asks the candidate questions and reacts
  in real time via WebRTC.
- Azure Speech handles speech-to-text for the candidate's spoken answers.
- Azure OpenAI drives the conversation (what to ask next, when to nudge a
  silent candidate, when to interrupt) and, after the interview ends, scores
  the transcript and writes the hiring recommendation.
- Cosmos DB stores resumes, job descriptions, and evaluation results.
- Azure Blob Storage stores the interview transcript, the candidate's
  recording, and the generated PDF report.
- Once evaluation finishes, HR is notified by email and an in-app
  notification.

For the full request/response flow and which file does what at each step,
see the diagrams in [`docs/KT/`](docs/KT/) — in particular
`Application_Flow_Interactive.html` and `Code_Files_By_Step.html`.

## Project Structure

```text
algo-ai-interviewer-step2-custom-UI/
├── backend/                              # Flask Backend Application
│   ├── app.py                            # App factory, SocketIO setup, and entry point
│   ├── config.py                         # Environment variables and session configuration
│   ├── cosmos_db/                        # Azure Cosmos DB repositories and clients
│   │   ├── client.py                     # Lazy CosmosClient with retry and REST fallback
│   │   ├── combined.py                   # Combined resume + JD fetching logic
│   │   ├── containers.py                 # Cosmos container initialization
│   │   ├── evaluations.py                # CRUD repository for interview evaluations
│   │   ├── jobs.py                       # Repository for Job Descriptions (JDs)
│   │   ├── resumes.py                    # Repository for candidate resumes
│   │   └── users.py                      # Repository for user records
│   ├── routes/                           # Flask HTTP & WebSocket Blueprints
│   │   ├── avatar.py                     # Avatar tokens, client registration, config
│   │   ├── debug.py                      # Liveness checks and debug data endpoints
│   │   └── interview/                    # Live interview session routes
│   │       ├── integrity.py              # Camera, tab-switching, and integrity violations
│   │       ├── interrupt.py              # Avatar speech interruption endpoints
│   │       ├── nudge.py                  # Candidate nudge, pause, and VAD analysis
│   │       ├── session.py                # Status polling, audio recording & transcript upload
│   │       ├── start.py                  # Session initialization & greeting generation
│   │       └── turn.py                   # Candidate response handling (SSE stream)
│   └── services/                         # Core Domain & Integration Services
│       ├── anti_cheating/                # Anti-cheating & proctoring monitors
│       │   ├── camera_integrity_manager.py # Face presence and camera stream validation
│       │   ├── reconnect_manager.py      # Session disconnection and resume recovery
│       │   ├── tab_switch_manager.py     # Tab switch & fullscreen breach tracker
│       │   └── violation_manager.py      # Aggregated violation logging and policy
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
│       ├── blob_storage.py               # Azure Blob Storage (recordings, transcripts, PDFs)
│       ├── email_service.py              # HR notification emails via SMTP
│       ├── notification_service.py       # In-app notifications in Cosmos DB
│       ├── speech_service.py             # Azure Speech STT/TTS & WebRTC ICE tokens
│       └── vad_service.py                # Silero Voice Activity Detection over Socket.IO
│
├── frontend/                             # Frontend Applications
│   └── app/                              # React + Vite Application
│       ├── public/                       # Static assets served as-is
│       │   ├── mediapipe/                # MediaPipe vision WASM bundles
│       │   ├── models/                   # Face landmark detector model (.task)
│       │   └── vad-processor.js          # AudioWorklet processor for VAD
│       ├── src/                          # Application source code
│       │   ├── api/                      # Backend API client integration
│       │   ├── components/               # Modular UI Components
│       │   │   ├── AvatarPanel.jsx       # Azure talking avatar WebRTC display
│       │   │   ├── CameraPreview.jsx     # Candidate camera feed & proctoring canvas
│       │   │   ├── CandidateIdForm.jsx   # Candidate login and session start form
│       │   │   ├── IntegrityWarningBanner.jsx # Real-time violation warnings
│       │   │   ├── PhaseProgressBar.jsx  # Visual progress across interview phases
│       │   │   └── SetupScreen.jsx       # Camera/mic permissions & pre-flight check
│       │   ├── engine/                   # Pure JS logic engines & state controllers
│       │   │   ├── audioPipeline.js      # Microphone capture & VAD processing
│       │   │   ├── avatarSession.js      # Azure WebRTC avatar connection manager
│       │   │   ├── integrityMonitor.js   # MediaPipe face tracking & multiple faces
│       │   │   ├── InterviewEngine.js    # Master interview state coordinator
│       │   │   ├── mediaRecorderModule.js# Audio/video recording & upload
│       │   │   ├── sseStream.js          # Server-Sent Events response consumer
│       │   │   ├── sttRecognizer.js      # Azure Speech SDK live STT recognizer
│       │   │   └── tabLockdown.js        # Fullscreen enforcement & blur detection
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
├── .env.example                          # Environment variables template
├── Dockerfile                            # Production container definition
├── pyproject.toml                        # Ruff and pytest configuration
├── requirements.txt                      # Python dependencies
└── README.md                             # Project documentation
```

## Prerequisites

- Python 3.10+ (the Docker image uses 3.10-slim; anything 3.10–3.13 works locally)
- Node.js 18+ and npm
- pip
- An Azure subscription with:
  - **Azure Cognitive Services Speech** (for STT/TTS and the talking avatar)
  - **Azure OpenAI** (a chat-completions deployment)
  - **Azure Cosmos DB** (SQL API)
  - **Azure Blob Storage**
- (Optional) a Gmail account for HR notification emails

## Environment Variables

Copy `backend/.env.example` to `backend/.env` (never committed) and fill in
real values. Nothing has a working default for the Azure services — the app
will fail fast or run in a degraded mode without them.

| Variable | Required | Default | Used for |
|---|---|---|---|
| `SPEECH_KEY` | Yes | — | Azure Speech STT/TTS + avatar |
| `SPEECH_REGION` | No | `eastus` | Azure Speech region |
| `AVATAR_CHARACTER` | No | — | Avatar character name |
| `AVATAR_STYLE` | No | — | Avatar style |
| `TTS_VOICE` | No | — | Text-to-speech voice |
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
| `AZURE_BLOB_ACCOUNT_NAME` / `AZURE_BLOB_ACCOUNT_KEY` | (or this pair) | — | Blob Storage account credentials |
| `AZURE_INTERVIEW_CONTAINER` | No | `algo-interview-files` | Container for transcripts/recordings |
| `AZURE_BLOB_EVALUATIONS_CONTAINER` | No | `algo-evaluations` | Container for PDF reports |
| `PDF_OUTPUT_DIR` | No | `reports` | Local scratch dir for generated PDFs before upload |
| `HR_EMAIL` | No | `""` | HR notification recipient |
| `EMAIL_SENDER` / `EMAIL_SENDER_PASSWORD` | No | `""` | Gmail SMTP sender credentials |
| `EMAIL_RECEIVER` | No | `""` | Fallback email recipient |
| `FLASK_SECRET_KEY` | **Yes in production** | `dev-secret-change-me` | Flask session secret — set this explicitly before deploying |
| `CORS_ALLOW_ORIGIN` | No | `*` (reflects request origin) | Restrict CORS to a specific origin |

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

## Run Locally

Running the application locally requires two terminals (one for the Flask backend, and one for the React/Vite frontend):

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
npm install        # (if not installed yet)
npm run dev
```
- Vite dev server starts at **`http://localhost:5173`**.
- Open **`http://localhost:5173`** in your browser to access the interview UI.
- Requests to `/api`, `/socket.io`, and `/vad` are automatically proxied to Flask on port 5000.

### Useful Endpoints:
- **Interview UI (Vite Dev Server)**: http://localhost:5173/
- **Healthcheck**: http://localhost:5000/api/healthcheck
- **List resume IDs** (dev only): http://localhost:5000/api/debug/resumes
- **List JD IDs** (dev only): http://localhost:5000/api/debug/jds

Start an interview by POSTing a resume ID:

```bash
curl -X POST http://localhost:5000/api/startInterview \
  -H "Content-Type: application/json" \
  -d '{"resume_id": "<a resume id from /api/debug/resumes>"}'
```

## Run with Docker

The Docker image builds the React/Vite frontend and serves it through Flask,
so the complete app uses one host port: **5000**. Run these commands from the
repository root. Create `backend/.env` from `backend/.env.example` and fill in
the service settings first:

```bash
docker build -t algo-interviewer .
docker run --rm --name algo-interviewer \
  --env-file backend/.env \
  -p 5000:5000 \
  algo-interviewer
```

Open **http://localhost:5000**. The same port serves the interview UI, API,
Socket.IO, and the Silero VAD WebSocket. No separate Vite server is needed
when testing the Docker image. For local development with hot reload, use the
two-terminal steps above instead: Vite runs on **5173** and proxies API and
WebSocket traffic to Flask on **5000**.

The Dockerfile uses a Node build stage for the frontend and a Python 3.10-slim
runtime stage. It installs PyTorch from the CPU wheel index because this
application uses Silero's ONNX inference path rather than GPU inference.
Docker reads secrets from `backend/.env` at container startup; the env file is
excluded from the image.

### Build for Azure Container Apps

Azure Container Apps requires a `linux/amd64` image. On Apple Silicon, build
for that platform explicitly, then push the registry tag:

```bash
docker buildx build --platform linux/amd64 \
  -t algo-interviewer:latest \
  -t dockerhubalgo/algo-interviewer:20261016 \
  --load .
docker push dockerhubalgo/algo-interviewer:20261016
```

Replace `20261016` with a new version tag, then configure Azure Container Apps
to use `dockerhubalgo/algo-interviewer:20261016`. The container listens on port
**5000**; configure the Container App ingress target port as `5000`.

## Key API Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Serves the interview UI |
| `GET` | `/api/config` | Client-side timing config |
| `GET` | `/api/getSpeechToken` | Azure Speech STT/TTS token |
| `GET` | `/api/getIceToken` | WebRTC ICE relay token for the avatar |
| `POST` | `/api/connectAvatar` | Registers the avatar client |
| `POST` | `/api/startInterview` | Fetches resume+JD, creates the session, returns the greeting |
| `POST` | `/api/userResponseStream` | Streams the candidate's answer, returns the next AI question (SSE) |
| `GET` | `/api/sessionStatus` | Polled by the client every 5s |
| `POST` | `/api/saveTranscription` | Periodic transcript autosave |
| `POST` | `/api/uploadRecordingBlock` | Stages a small candidate recording block in Azure Blob Storage |
| `POST` | `/api/completeRecording` | Commits staged recording blocks into a WebM blob |
| `POST` | `/api/finalizeInterview` | Ends the session; kicks off background evaluation |
| `GET` | `/api/healthcheck` | Liveness check |

Full route list: `backend/routes/avatar.py`, `backend/routes/interview/`,
`backend/routes/debug.py`.

## How Evaluation Works

Once `/api/finalizeInterview` is called, a background thread runs
`services.evaluation.evaluate_candidate()`:

1. Re-fetches the resume + JD from Cosmos DB (`backend/cosmos_db/combined.py`)
2. Assesses interview quality (duration, meaningful-answer count)
3. Groups the JD into technical evaluation categories, then scores technical
   and soft skills via Azure OpenAI (`services/evaluation/scoring/`)
4. Generates the hiring recommendation + executive summary
5. Builds the PDF report (`services/evaluation/report/`) and uploads it to
   Blob Storage
6. Persists the evaluation to Cosmos and marks the resume `completed`
7. Emails HR and posts an in-app notification

Every LLM prompt used in this flow lives in one file:
`backend/services/evaluation/prompts.py`. Prompts for the *live* interview
(the main system prompt, semantic VAD, AI-interrupt decisions, silence
nudges) live in `backend/services/interview_session/prompts.py` (and `backend/prompts.py`), since that's a distinct
concern from post-interview scoring.

## Testing

```bash
pip install pytest ruff

# Backend unit tests (no Azure calls — dummy credentials only)
pytest -q

# Lint (bug-catching rules on legacy code, full rules on tests/)
ruff check backend tests
```

`tests/conftest.py` makes `backend/` importable and sets dummy Azure
credentials so `config.py`/`cosmos_db_connector` import cleanly without a
real `.env`. Nothing in the suite makes a live Azure call — Cosmos- and
Speech-touching routes (`/api/healthcheck`, `/api/debug/*`) are intentionally
left untested here since they'd be slow/flaky without real credentials.
CI (`.github/workflows/ci.yml`) runs this on every push/PR against Python
3.10 and 3.11.

## Known Housekeeping

Two files are confirmed dead code — not imported or registered anywhere —
and are safe to delete: `backend/function.py` and
`backend/semantic_endpoint_route.py`. See
[`docs/KT/Backend_Refactoring_Guide.pdf`](docs/KT/Backend_Refactoring_Guide.pdf)
and [`docs/KT/Hardcoded_Values_Audit.pdf`](docs/KT/Hardcoded_Values_Audit.pdf)
for the full list of known cleanup items.

## Notes

- In local development, the React frontend runs on Vite (`http://localhost:5173`) and proxies API and WebSocket requests to the Flask backend (`http://localhost:5000`).
- Session state is in-memory only (`config.interview_sessions`); restarting
  the Flask process loses any in-progress interviews. A background thread
  evicts idle sessions after 2 hours.
- Logging is configured once in `app.py` via `logging.basicConfig()`; all
  `services/` and `repositories/` modules log through
  `logging.getLogger(__name__)`.
