# AI Based Recruitment Platform

This document outlines the high-level architecture of the AI Based Recruitment Platform: a candidate-facing browser interview with a live AI avatar, followed by automated post-interview evaluation and report generation.

There is no Microsoft Teams or Graph API integration in this build — the candidate interacts entirely through a browser-based custom UI, connected directly to Azure Speech and Azure OpenAI over WebRTC/HTTP from a Flask backend.

---

## Step 1: Interview in the Browser

The interview phase is a real-time loop between the candidate and the AI, running entirely in the browser. The candidate opens the interview link, a talking avatar greets them over WebRTC, and every spoken exchange flows through Azure Speech and Azure OpenAI.

### Core Architecture Flow

```mermaid
graph TD
    classDef azure fill:#0078D4,stroke:#005A9E,stroke-width:2px,color:#fff;
    classDef browser fill:#4338CA,stroke:#2C2470,stroke-width:2px,color:#fff;
    classDef process fill:#f9f9f9,stroke:#333,stroke-width:2px;
    classDef data fill:#1F7A4D,stroke:#0B5A2E,stroke-width:2px,color:#fff;

    subgraph Candidate_Client [Candidate's Browser]
        Setup[Setup Screen: enters Resume ID]:::browser
        LiveUI[Live Interview UI: avatar video, mic, subtitles]:::browser
    end

    subgraph Backend [Flask Backend]
        StartAPI["/api/startInterview<br/>routes_interview/start.py"]:::process
        TurnAPI["/api/userResponseStream<br/>routes_interview/turn.py"]:::process
        Session["services/interview_session/<br/>phase machine, turn generation"]:::process
        Prompts[prompts.py:<br/>system / VAD / interrupt / nudge prompts]:::process
    end

    subgraph Azure_Services [Azure Services]
        Speech[Azure Speech:<br/>STT + TTS + Avatar WebRTC]:::azure
        OpenAI[Azure OpenAI:<br/>next-question generation]:::azure
    end

    subgraph Storage [Azure Cosmos DB + Blob Storage]
        Cosmos[(Cosmos DB:<br/>resume + linked JD)]:::data
        Blob[(Blob Storage:<br/>transcript + recording)]:::data
    end

    Setup --> StartAPI
    StartAPI --> Cosmos
    StartAPI --> Session
    Session --> Prompts
    Session --> LiveUI

    LiveUI <--> Speech
    LiveUI --> TurnAPI
    TurnAPI --> Session
    Session --> OpenAI
    OpenAI --> TurnAPI
    TurnAPI --> LiveUI

    Session -.autosave.-> Blob
```

### Key Azure Services Utilized

| Azure Service | Role / Functionality |
| :--- | :--- |
| **Azure Speech (STT)** | Transcribes the candidate's voice into text in real time via the browser's Azure Speech SDK connection. |
| **Azure Speech Avatar (WebRTC)** | Renders the photorealistic talking avatar and streams its speech back to the candidate's browser over a WebRTC peer connection, using an ICE relay token issued by the backend. |
| **Azure OpenAI** | Drives the conversation: decides the next question, whether to nudge a silent candidate, and whether to interrupt an over-long answer — grounded in the resume, JD, and phase-specific prompts from `backend/prompts.py`. |
| **Azure Cosmos DB** | Stores the candidate's resume and job description (read once at interview start via `cosmos_db_connector/`), joined by the `jd_id` field on the resume document. |
| **Azure Blob Storage** | Stores the running interview transcript and the candidate's recording throughout the interview (autosaved periodically, not just at the end), plus the final PDF evaluation report. |

### Interview Session Lifecycle

1. **Start** — `POST /api/startInterview` (`routes_interview/start.py`) fetches the resume + linked JD from Cosmos DB, creates the in-memory session (`services.interview_session.create_session()`), and returns the AI's opening greeting.
2. **Live turns** — every candidate answer streams through `POST /api/userResponseStream` (`routes_interview/turn.py`); `services.interview_session`'s phase machine tracks progress across 9 phases (`GREETING` → `ROLE_CONFIRMATION` → `EXPERIENCE_DEEP_DIVE` → `PROJECTS_DISCUSSION` → `SKILLS_COVERAGE` → `JD_ALIGNMENT` → `BEHAVIORAL` → `CANDIDATE_QUESTIONS` → `CLOSING`) and decides when to advance.
3. **Silence & interrupts** — `routes_interview/nudge.py` and `routes_interview/interrupt.py` handle a silent or stuck candidate (nudges) and an over-long answer (AI-initiated interrupt), both driven by dedicated prompts in `backend/prompts.py`.
4. **Autosave** — the transcript and recording are uploaded to Blob Storage throughout the interview, not only at the end, so a dropped connection never loses the session.
5. **Housekeeping** — a daemon thread evicts idle sessions from the in-memory session store after 2 hours, force-saving any unsaved transcript first.
6. **End** — `POST /api/finalizeInterview` (`routes_interview/session.py`) ends the session and hands off to the background evaluation flow below; the HTTP response returns immediately.

---

## Step 2: Report Generation / Evaluation

After the interview ends, the platform scores the transcript against the candidate's resume and job description, entirely in a background thread — the candidate is never kept waiting for this.

### Evaluation Flow

```mermaid
graph LR
    classDef azure fill:#0078D4,stroke:#005A9E,stroke-width:2px,color:#fff;
    classDef evaluation fill:#E1DFDD,stroke:#333,stroke-width:2px;
    classDef dashboard fill:#107C10,stroke:#0B5A0B,stroke-width:2px,color:#fff;

    subgraph Data_Inputs [Inputs]
        direction TB
        Transcript[Interview Transcript<br/>Blob Storage]:::azure
        ResumeJD[Resume + JD<br/>Cosmos DB, re-fetched]:::azure
    end

    Orchestrator["evaluate_candidate()<br/>services/evaluation/orchestrator.py"]:::evaluation

    subgraph Evaluators [services/evaluation/scoring/]
        direction TB
        TechEval[technical_scoring.py:<br/>LLM scores technical skills]:::evaluation
        SoftEval[soft_skills_scoring.py:<br/>LLM scores soft skills]:::evaluation
    end

    LLM[Azure OpenAI:<br/>scoring + hiring recommendation]:::azure
    Report["build_pdf()<br/>services/evaluation/report/"]:::evaluation
    Persist[(Cosmos DB: evaluation saved<br/>Blob Storage: PDF uploaded)]:::azure
    Notify[Email + In-App Notification<br/>to HR]:::dashboard

    Transcript --> Orchestrator
    ResumeJD --> Orchestrator
    Orchestrator --> TechEval
    Orchestrator --> SoftEval
    TechEval --> LLM
    SoftEval --> LLM
    LLM --> Orchestrator
    Orchestrator --> Report
    Report --> Persist
    Persist --> Notify
```

### Evaluation Process Breakdown

1. **Trigger** — `POST /api/finalizeInterview` launches `_process_background_evaluation()` in a daemon thread, which reads the latest transcript from Blob Storage and calls `services.evaluation.evaluate_candidate(resume_id, transcript_path)` — the single public entry point into the whole evaluation package.
2. **Data re-fetch** — the resume and JD are re-fetched fresh from Cosmos DB via `repositories/evaluation_repo.py` (not reused from the live session state).
3. **Quality assessment** — `services/evaluation/quality_checks.py` computes interview duration and counts meaningful (non-filler, non-one-word) candidate answers, flagging short or low-engagement interviews so scoring is conservative rather than generous.
4. **Technical & soft-skills scoring** — `services/evaluation/scoring/technical_scoring.py` first groups the JD into evaluation categories, then scores the transcript against them; `soft_skills_scoring.py` scores communication, problem-solving, leadership, collaboration, and adaptability. Both are Azure OpenAI calls using prompts from `services/evaluation/prompts.py`, reusing the single shared `openai_client` from `config.py`.
5. **Hiring recommendation** — a further Azure OpenAI call combines the technical/soft-skill results into a hiring recommendation and executive summary.
6. **Report generation** — `services/evaluation/report/pdf_report.py` renders the full evaluation into a PDF (score cards, skill tables, strengths/weaknesses, the Q&A transcript by phase), which is uploaded to Blob Storage alongside the transcript and recording.
7. **Persistence** — the evaluation document is written to the Cosmos `evaluations` container and the candidate's resume record is flipped to `completed`.
8. **HR notification** — `email_service.py` sends an SMTP email and `notification_service.py` writes an in-app notification (Cosmos `notifications` container, 72h TTL) so HR sees the result on the dashboard.

---

## Backend Module Architecture

The backend (`backend/`) is a Flask app organized into three layers, each split into small, single-responsibility packages rather than large flat files:

```mermaid
graph TD
    classDef api fill:#4338CA,stroke:#2C2470,stroke-width:2px,color:#fff;
    classDef biz fill:#2C2470,stroke:#1a1548,stroke-width:2px,color:#fff;
    classDef data fill:#1F7A4D,stroke:#0B5A2E,stroke-width:2px,color:#fff;

    subgraph API [Routes Layer]
        RA["routes_avatar.py<br/>SPA, config, speech/ICE tokens"]:::api
        RI["routes_interview/<br/>start, turn, interrupt, nudge, session"]:::api
        RD["routes_debug.py<br/>debug + healthcheck"]:::api
    end

    subgraph Business [Business Logic Layer]
        IS["services/interview_session/<br/>phase machine, turn generation"]:::biz
        PR["prompts.py<br/>interview prompts"]:::biz
        SS["speech_service.py<br/>Speech/ICE token issuance"]:::biz
        EV["services/evaluation/<br/>orchestrator, scoring/, report/, prompts.py"]:::biz
    end

    subgraph Integration [Integration Layer]
        CC["cosmos_db_connector/<br/>client, resumes, jobs, users, combined"]:::data
        BS["blob_storage.py"]:::data
        RP["repositories/evaluation_repo.py"]:::data
        CFG["config.py<br/>env vars, shared clients"]:::data
    end

    RA --> SS
    RI --> IS
    RI --> EV
    IS --> PR
    IS --> CC
    IS --> BS
    EV --> RP
    RP --> CC
    IS --> CFG
    EV --> CFG
```

| Layer | Package | Responsibility |
| :--- | :--- | :--- |
| Routes | `routes_avatar.py` | SPA serving, `/api/config`, Speech/ICE token endpoints, avatar client registration |
| Routes | `routes_interview/` | Interview lifecycle — split into `start.py`, `turn.py`, `interrupt.py`, `nudge.py`, `session.py` (one Blueprint, `interview_bp`, shared across all five) |
| Routes | `routes_debug.py` | `/api/debug/*` and `/api/healthcheck` |
| Business logic | `services/interview_session/` | Session state, 9-phase machine, turn generation, silence/interrupt handling (package) |
| Business logic | `prompts.py` | Every LLM prompt used during the *live* interview |
| Business logic | `speech_service.py` | Azure Speech token + WebRTC ICE token issuance |
| Business logic | `services/evaluation/` | Post-interview scoring, split into `orchestrator.py`, `scoring/` (technical + soft skills), `report/` (PDF builder + `helper.py`), `prompts.py`, `text_builders.py`, `quality_checks.py`, `settings.py` |
| Integration | `cosmos_db_connector/` | Cosmos DB access, split into `client.py`, `resumes.py`, `jobs.py`, `users.py`, `combined.py`, `diagnostics.py`, `containers.py`, `helpers.py`, `formatters.py` |
| Integration | `blob_storage.py` | Blob Storage access — transcript, recording, PDF report |
| Integration | `repositories/evaluation_repo.py` | Cosmos DB access scoped to the evaluation flow, reusing the shared `cosmos_db_connector` client |
| Integration | `config.py` | Environment variables, the single shared Azure OpenAI client, in-memory session store |

Every package's `__init__.py` re-exports its public functions, so the module boundary is internal — no caller outside the package needs to know it was ever a single flat file.

For the full request/response trace and a file-by-file map of which code runs at each step, see the interactive diagrams in [`docs/KT/`](docs/KT/Application_Flow_Interactive.html) and [`docs/KT/Code_Files_By_Step.html`](docs/KT/Code_Files_By_Step.html).
