# AI-Interviewer frontend (React + Vite)

Replaces the old Flask/Jinja2 page (`frontend/templates/index.html` +
`frontend/static/interview.js`) with a React app. The interview logic itself
(Inworld STT/TTS, optional Azure Speech fallback, Silero VAD, MediaRecorder compositing, SSE
streaming, silence/turn-taking timers) is ported nearly line-for-line into
`src/engine/` as plain JS — React only owns rendering; see `src/engine/InterviewEngine.js`
for the entry point.

## Develop

```bash
npm install
npm run dev
```

Runs on `http://localhost:5173` and proxies `/api`, `/socket.io`, and `/vad`
to the Flask backend on `http://localhost:5000` (see `vite.config.js`) — so
run `python backend/app.py` alongside `npm run dev` for a working dev setup
with hot reload.

## Build

```bash
npm run build
```

Outputs to `frontend/static/dist/` (outside this folder — see
`vite.config.js`'s `build.outDir`). Flask serves that directory directly;
`routes_avatar.py`'s `/` route returns `dist/index.html`, and runtime config
(avatar character/style/voice/etc.) is fetched from `/api/config` instead of
being Jinja2-injected.

The Docker image builds this automatically (see the repo's `Dockerfile`,
which has a Node build stage for this app ahead of the Python stage).
