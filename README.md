# Algo AI-Based Recruiting — Step 2 (Custom UI)

An AI-driven interview platform: a candidate talks to a live, AI-generated
avatar over WebRTC, the interview is scored automatically once it ends, and
HR gets a PDF report plus a notification. Backend is Flask; the frontend is
a single-page vanilla-JS app served directly by Flask (no build step).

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

```
backend/
  app.py                        Flask app factory + entry point
  config.py                     env vars, shared OpenAI client, in-memory session store
  prompts.py                    live interview LLM prompt templates
  routes_avatar.py               /, /api/config, /api/getSpeechToken, /api/connectAvatar
  routes_interview/              interview lifecycle routes (package)
    __init__.py                  defines interview_bp, imports the submodules below
    start.py                     POST /api/startInterview
    turn.py                      /api/userResponse(+Stream)
    interrupt.py                 notify/resume-after-interrupt routes
    nudge.py                     semanticVad, nudgeCandidate, analyzeCandidate, aiInterruptStream
    session.py                   sessionStatus, saveTranscription, uploadRecording, finalizeInterview, notifications
  routes_debug.py                /api/debug/*, /api/healthcheck
  speech_service.py              Azure Speech token + WebRTC ICE token issuance
  cosmos_db_connector/           Cosmos DB access (package)
    __init__.py                  re-exports the full public API
    client.py                    transport — lazy/cached CosmosClient, REST fallback
    helpers.py                   id validation, safe JSON coercion
    formatters.py                resume/JD plain-text formatters
    resumes.py / jobs.py / users.py
    combined.py                  resume + linked/best JD fetchers
    diagnostics.py                diagnose_cosmos()
    containers.py                 initialize_cosmos_containers()
  blob_storage.py                Blob Storage access — transcript, recording, PDF report
  email_service.py                HR notification email (SMTP)
  notification_service.py        in-app HR notification (Cosmos)
  repositories/
    evaluation_repo.py           Cosmos DB access for the evaluation flow
  services/
    interview_session/           live interview session service (package)
      __init__.py                 re-exports public session functions & constants
      phases_config.py            phase names & duration limits (PHASES, PHASE_MINS)
      phase_manager.py            phase state machine & transition rules
      session_factory.py          session state initialization (create_session)
      response_generation.py     AI response generation & sentence streaming
      speech_analysis.py          semantic VAD & candidate interrupt analysis
      prompts.py                  system prompt templates & nudge/VAD prompt text
      text_helpers.py             role confirmation & answer-quality pure checks
      transcription.py            autosave & turn persistence helpers
      nudges.py                   silence & stuck-candidate nudges
    evaluation/
      __init__.py                 re-exports evaluate_candidate()
      orchestrator.py             evaluate_candidate() — coordinates the whole flow
      prompts.py                  every LLM prompt template used during evaluation
      text_builders.py            resume/JD -> plain text for LLM prompts
      quality_checks.py           interview duration, Q&A grouping, answer-quality checks
      settings.py                 TEMPERATURE, MAX_TOKENS, PDF_OUTPUT_DIR
      scoring/
        technical_scoring.py      LLM calls that score technical skills
        soft_skills_scoring.py    LLM call that scores soft skills
      report/
        pdf_report.py             build_pdf(), get_recommendation(), PHASE_LABELS
        helper.py                 private PDF flowables/table builders
  .env.example                    environment variable template

frontend/
  templates/index.html           the whole interview UI (setup screen + live view)
  static/interview.js            all client-side logic (mic, avatar, STT, recording)
  static/interview.css           styling
  static/vad-processor.js        client-side voice-activity-detection AudioWorklet

tests/                            pytest suite — no Azure calls
  conftest.py                     makes backend/ importable, sets dummy Azure env vars
  test_config.py / test_prompts.py / test_interview_session.py / test_evaluator.py / test_routes.py

.github/workflows/ci.yml          CI: ruff lint + pytest + compileall
pyproject.toml                    ruff & pytest config
docs/KT/                          architecture diagrams, refactoring guide, audits
```

## Prerequisites

- Python 3.10+ (the Docker image uses 3.10-slim; anything 3.10–3.13 works locally)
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

```bash
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS/Linux

pip install -r requirements.txt
```

## Run Locally

```bash
cd backend
python app.py
```

Then open:
- **Interview UI**: http://localhost:5000/
- **Healthcheck**: http://localhost:5000/api/healthcheck
- **List resume IDs** (dev only): http://localhost:5000/api/debug/resumes
- **List JD IDs** (dev only): http://localhost:5000/api/debug/jds

Start an interview by POSTing a resume ID:

```bash
curl -X POST http://localhost:5000/api/startInterview \
  -H "Content-Type: application/json" \
  -d '{"resume_id": "<a resume id from /api/debug/resumes>"}'
```

The startup diagnostics printed to the console will flag any missing
Speech/Cosmos configuration before you get further.

## Run with Docker

```bash
docker build -t algo-interviewer .
docker run -p 5000:5000 --env-file backend/.env algo-interviewer
```

The image is Python 3.10-slim; it installs `requirements.txt`, copies in
`backend/` and `frontend/`, and runs `python app.py` from inside `backend/`
so relative paths to the frontend resolve correctly.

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
| `POST` | `/api/uploadRecording` | Uploads the candidate's recording |
| `POST` | `/api/finalizeInterview` | Ends the session; kicks off background evaluation |
| `GET` | `/api/healthcheck` | Liveness check |

Full route list: `backend/routes_avatar.py`, `backend/routes_interview/`,
`backend/routes_debug.py`.

## How Evaluation Works

Once `/api/finalizeInterview` is called, a background thread runs
`services.evaluation.evaluate_candidate()`:

1. Re-fetches the resume + JD from Cosmos DB (`repositories/evaluation_repo.py`)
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

- The frontend is served directly by Flask — no separate build step or dev
  server needed.
- Session state is in-memory only (`config.interview_sessions`); restarting
  the Flask process loses any in-progress interviews. A background thread
  evicts idle sessions after 2 hours.
- Logging is configured once in `app.py` via `logging.basicConfig()`; all
  `services/` and `repositories/` modules log through
  `logging.getLogger(__name__)`.
