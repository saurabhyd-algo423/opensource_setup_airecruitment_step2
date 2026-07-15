# Step 2 (Custom UI)

This step contains a custom AI interview experience with a Flask backend and a browser-based frontend for live interview sessions.

## Overview

The custom UI solution provides:
- a Flask API for interview orchestration
- Azure Speech and OpenAI integration for conversational interviewing
- a frontend interface for candidate interaction
- storage and evaluation hooks for interview transcripts and reports

## Project Structure

- backend/app.py - Flask application entry point
- backend/config.py - environment and service configuration
- backend/routes_avatar.py - avatar and config routes
- backend/routes_interview.py - interview lifecycle endpoints
- backend/routes_debug.py - diagnostics and health endpoints
- backend/speech_service.py - Azure Speech helpers
- backend/interview_session.py - interview workflow logic
- frontend/templates/ - HTML templates for the UI
- frontend/static/ - CSS, JavaScript, and audio/VAD assets

## Prerequisites

- Python 3.11+
- pip
- Azure Speech credentials
- Azure OpenAI credentials
- Cosmos DB and Blob Storage access (if enabled)

## Installation

```bash
cd backend
pip install -r ../requirements.txt
```

## Run Locally

```bash
cd backend
python app.py
```

Then open:
- http://localhost:5000

## Notes

- The frontend is served directly by Flask during development.
- Make sure the required environment variables are configured before starting the backend.
- Health and debug routes are available for inspection during development.
