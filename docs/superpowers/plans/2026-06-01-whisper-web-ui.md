# Whisper Web UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local web UI for Vietnamese Whisper transcription with upload, job folders, live progress, live transcript preview, and result downloads.

**Architecture:** Add a small standard-library Python web app under `whisper_web/`. The server exposes JSON APIs, Server-Sent Events for live job updates, static frontend assets, and starts Whisper as a subprocess so segment output can be streamed while conversion runs.

**Tech Stack:** Python 3.12 standard library, existing `openai-whisper` CLI, HTML/CSS/JavaScript, pytest.

---

### File Structure

- Create `whisper_web/__init__.py`: package marker.
- Create `whisper_web/config.py`: paths, defaults, ffmpeg setup.
- Create `whisper_web/jobs.py`: job folder naming, metadata read/write, file listing, zip creation.
- Create `whisper_web/worker.py`: subprocess command construction and event streaming into job state.
- Create `whisper_web/server.py`: HTTP routes, upload handling, SSE, downloads, static serving.
- Create `whisper_web/static/index.html`: OpenAI-inspired workspace UI.
- Create `whisper_web/static/styles.css`: visual design.
- Create `whisper_web/static/app.js`: upload, job list, SSE, downloads.
- Create `tests/test_whisper_web_jobs.py`: job folder and metadata behavior.
- Create `tests/test_whisper_web_worker.py`: command and output parsing behavior.
- Modify `HUONG_DAN_CHAY_VI.md`: add web UI run instructions.

### Task 1: Job Storage

- [ ] Write tests for slug generation, job creation, metadata persistence, result listing, and ZIP creation.
- [ ] Implement `whisper_web/config.py` and `whisper_web/jobs.py`.
- [ ] Run `.\.venv\Scripts\python.exe -m pytest tests/test_whisper_web_jobs.py -q` and verify it passes.

### Task 2: Worker Events

- [ ] Write tests for Whisper command construction and realtime segment line parsing.
- [ ] Implement `whisper_web/worker.py` with an in-memory event hub and subprocess worker.
- [ ] Run `.\.venv\Scripts\python.exe -m pytest tests/test_whisper_web_worker.py -q` and verify it passes.

### Task 3: HTTP Server

- [ ] Implement `whisper_web/server.py` routes:
  - `GET /`
  - `GET /static/<file>`
  - `GET /api/health`
  - `GET /api/jobs`
  - `POST /api/jobs`
  - `GET /api/jobs/<job_id>`
  - `GET /api/jobs/<job_id>/events`
  - `GET /api/jobs/<job_id>/files/<filename>`
  - `GET /api/jobs/<job_id>/download.zip`
- [ ] Keep upload handling single-job-at-a-time for the first version.
- [ ] Run import checks for `whisper_web.server`.

### Task 4: Frontend Workspace A

- [ ] Implement `index.html`, `styles.css`, and `app.js`.
- [ ] UI must include file manager sidebar, upload panel, model/language/output controls, progress timeline, live transcript panel, result download buttons, and old job reopening.
- [ ] Use neutral OpenAI-like visual style: restrained colors, dense but readable workspace, no landing page.

### Task 5: Documentation and Verification

- [ ] Update `HUONG_DAN_CHAY_VI.md` with web UI commands.
- [ ] Run focused tests for new modules.
- [ ] Start local server with `.\.venv\Scripts\python.exe -m whisper_web.server`.
- [ ] Verify `GET /api/health` returns JSON.
- [ ] If feasible, run a short sample job with `tests/jfk.flac` and confirm outputs/downloads.

### Task 6: Delete Confirmation and Public Google Drive Links

- [ ] Write tests for deleting completed/error jobs, rejecting deletion for running jobs, parsing Google Drive file ids, and creating a job from downloaded Drive content.
- [ ] Add backend helpers for safe job deletion and public Google Drive downloads.
- [ ] Add HTTP routes:
  - `DELETE /api/jobs/<job_id>`
  - `POST /api/jobs/drive`
- [ ] Update frontend with a Google Drive link input and a delete confirmation modal.
- [ ] Update `HUONG_DAN_CHAY_VI.md` with Google Drive and delete usage.
- [ ] Run focused tests and restart the local web server.

### Task 7: Google Drive Download Progress

- [ ] Write tests for chunked Google Drive download progress callbacks.
- [ ] Change Drive job creation to return a `downloading` job immediately.
- [ ] Download Google Drive file in a background thread, publish `download` SSE events, then start Whisper.
- [ ] Add a circular download progress indicator with percent and source label in the frontend.
- [ ] Run focused tests and restart the local web server.

### Task 8: Active Job Cancellation

- [ ] Write tests for cancelling running/downloading jobs and rejecting cancellation for completed jobs.
- [ ] Add cancellation state and process tracking in the worker.
- [ ] Add `POST /api/jobs/<job_id>/cancel`.
- [ ] Update frontend with a `Huy job` button and confirmation modal for active jobs.
- [ ] Run focused tests and restart the local web server.
