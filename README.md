# JARVIS AI — Personal Voice & Windows Automation Assistant

[![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20iOS%20PWA-0078D6?logo=windows&logoColor=white)](#)
[![Version](https://img.shields.io/badge/Version-0.6.x-00f0ff)](#)

**JARVIS** is a security-first, voice-controlled AI assistant for Windows that pairs a FastAPI backend, an allowlisted Windows desktop automation engine, Gemini / OpenAI-compatible AI planning, live web search, on-demand screen vision analysis, Microsoft Edge Neural TTS, and a mobile-first iPhone PWA with natural voice interruption (barge-in) and Tailscale-ready remote hardening.

---

## Key Features

- **4-Mode AI Planner ([`agent/planner.py`](agent/planner.py))**
  - **Conversational AI (`response`)**: Natural dialogue backed by bounded rolling conversation memory (default 8 turns) in [`agent/memory.py`](agent/memory.py).
  - **Live Web Search (`web_search`)**: Real-time web lookup via DuckDuckGo Lite with Wikipedia fallback ([`agent/web/search.py`](agent/web/search.py)), synthesized into concise spoken responses with cited sources.
  - **On-Demand Screen Vision (`screen_analysis`)**: Explicit, single-frame Windows desktop capture ([`agent/screen/capture.py`](agent/screen/capture.py)) analyzed via Gemini Vision. Never records continuously and never accesses webcams.
  - **Allowlisted Desktop Automation (`action`)**: Structured multi-step action plans with strict Pydantic validation and deterministic keyword-based fallback ([`intent/mapper.py`](intent/mapper.py)) if no LLM key is configured.
- **Neural Voice & Natural Barge-In ([`agent/tts.py`](agent/tts.py), [`phone/`](phone/))**
  - Server-side French neural speech synthesis using `edge-tts` (`fr-FR-HenriNeural`), returned as base64-encoded MP3 for reliable iOS Safari playback.
  - Client-side voice activity & interruption state machine allowing the user to interrupt JARVIS mid-sentence while preserving conversational context.
- **iPhone Mobile HUD PWA ([`phone/`](phone/))**
  - Dark futuristic HUD optimized for iOS Safari & mobile viewports (`375px`+ responsive header, wake-word hands-free toggle, audio/TTS toggles, remote auth modal, real-time telemetry dashboard, and Quick Commands deck).
- **Deterministic Quick Commands ([`agent/workflows.py`](agent/workflows.py))**
  - Predefined multi-step workflows (`gaming_mode`, `focus_mode`, `work_mode`, `music_mode`, `good_night`) built strictly on top of validated `ActionRegistry` primitives.
- **Remote Access Security ([`api/security.py`](api/security.py))**
  - Fail-closed remote protection: rejects remote requests with HTTP `503` if `JARVIS_API_KEY` is unset and HTTP `401` on invalid tokens.
  - Header-only authentication (`Authorization: Bearer <token>` or `X-JARVIS-API-KEY`) with constant-time comparison (`secrets.compare_digest`); query-string tokens are explicitly rejected.
  - Sliding-window in-memory rate limiting per client IP (`429 Too Many Requests`).
  - Dual HTTP (`8000`) + self-signed HTTPS (`8443`) support for iOS Safari Web Speech API and [Siri Shortcuts over Tailscale](docs/siri_shortcuts_guide.md).

---

## Architecture

```text
+-------------------------------------------------------------------+
|                        Clients & Interfaces                       |
|  - iPhone / Mobile PWA (/phone/)   - Apple Siri Shortcuts (/voice)|
|  - Local scripts / Swagger UI (/docs)                             |
+---------------------------------+---------------------------------+
                                  | HTTP :8000 / HTTPS :8443
                                  | Auth (Bearer / X-JARVIS-API-KEY) + Rate Limit
                                  v
+-------------------------------------------------------------------+
|                       FastAPI Layer (api/)                        |
|  - /health, /status (routes/health.py)                            |
|  - /command         (routes/commands.py)                          |
|  - /voice           (routes/voice.py)  --> Edge Neural TTS        |
|  - /api/quick-commands/* (routes/workflows.py)                    |
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|                       JarvisAgent (agent/core.py)                 |
|  +---------------------------+  +------------------------------+  |
|  | AIPlanner (planner.py)    |  | WorkflowRegistry             |  |
|  | - LLM Provider (Gemini /  |  | (workflows.py)               |  |
|  |   OpenAI-compatible)      |  +--------------+---------------+  |
|  | - ConversationMemory (8t) |                 |                  |
|  | - Web Search (DDG/Wiki)   |                 |                  |
|  | - Screen Capture (PIL)    |                 |                  |
|  | - Fallback Intent Mapper  |                 |                  |
|  +-------------+-------------+                 |                  |
|                |                               |                  |
|                v                               v                  |
|  +-------------------------------------------------------------+  |
|  | ActionRegistry (actions/registry.py) — Explicit Allowlist   |  |
|  | open_app | spotify_* | media_* | volume_* | browser_* |     |
|  | youtube_search | system_lock | system_sleep                 |  |
|  +-------------------------------------------------------------+  |
+-------------------------------------------------------------------+
```

### Security Model

1. **Zero Arbitrary Execution**: Clients never pass shell commands or filesystem paths. Every executable path lives in server-side `APP_ALLOWLIST` in [`config/settings.py`](config/settings.py), and subprocess execution avoids shell interpolation.
2. **Fail-Closed Remote Auth**: Loopback requests (`127.0.0.1`, `::1`, `localhost`) can be exempted for local development (`JARVIS_REQUIRE_AUTH_LOCAL=false`), whereas all remote requests require a configured `JARVIS_API_KEY`.
3. **Restricted CORS**: Dynamically detects local interfaces and optional Tailscale/extra origins from `.env`; wildcard `*` origins are never permitted.
4. **Secret Redaction**: `/status` exposes non-sensitive capability telemetry only and validates LLM model names against a strict allowlist regex so token-like strings are never leaked.

---

## Technologies Used

- **Backend**: Python 3.12+, FastAPI, Uvicorn, Pydantic v2, httpx, python-dotenv
- **AI & Multimodal**: Google Gemini REST + Vision API, OpenAI-compatible API support (OpenAI, Groq, OpenRouter, Ollama, LM Studio), Pillow (`ImageGrab`)
- **Voice**: Microsoft `edge-tts` (`fr-FR-HenriNeural`), Web Speech API / SpeechRecognition (iOS Safari)
- **Frontend**: Vanilla HTML5, CSS3 (glassmorphic Stark-inspired HUD), modular JavaScript PWA
- **Security & Networking**: RSA-2048 self-signed X.509 certificates (`cryptography`), Tailscale private mesh VPN compatibility
- **Testing**: `pytest`, `pytest-asyncio`, FastAPI `TestClient`

---

## Project Structure

```text
jarvis/
├── main.py                      # Entry point (dual HTTP :8000 + HTTPS :8443 server)
├── requirements.txt             # Python dependencies
├── .env.example                 # Environment configuration template
├── .gitignore                   # Excludes .env, certs/, _backups/, logs/, .venv/
│
├── config/
│   └── settings.py              # Centralized settings, CORS allowlist & APP_ALLOWLIST
│
├── api/
│   ├── server.py                # FastAPI app factory, CORS, /phone mount, /cert onboarding
│   ├── security.py              # Header Bearer auth, fail-closed checks & rate limiter
│   └── routes/
│       ├── health.py            # GET /health, GET /status
│       ├── commands.py          # POST /command
│       ├── voice.py             # POST /voice
│       └── workflows.py         # GET/POST /api/quick-commands
│
├── agent/
│   ├── core.py                  # JarvisAgent lifecycle & registries
│   ├── planner.py               # 4-mode AIPlanner + Pydantic plan validation
│   ├── memory.py                # Rolling 8-turn ConversationMemory
│   ├── tts.py                   # Edge Neural TTS synthesis & text sanitization
│   ├── workflows.py             # Deterministic quick-command workflows
│   ├── llm/
│   │   ├── base.py              # Abstract LLM provider interface
│   │   └── provider.py          # GeminiProvider & OpenAICompatibleProvider
│   ├── screen/
│   │   └── capture.py           # On-demand Windows desktop capture
│   └── web/
│       └── search.py            # DuckDuckGo Lite + Wikipedia search
│
├── actions/
│   ├── base.py                  # BaseAction & ActionResult models
│   ├── registry.py              # ActionRegistry allowlist dispatcher
│   ├── apps.py                  # OpenAppAction (Windows allowlisted apps)
│   ├── browser.py               # Browser open, web search & YouTube search actions
│   ├── media.py                 # Media playback, Spotify & Windows volume control
│   ├── system.py                # Session lock & sleep actions
│   └── window.py                # Win32 interactive desktop helpers
│
├── intent/
│   └── mapper.py                # Deterministic keyword fallback & wake-word stripping
│
├── phone/
│   ├── index.html               # Mobile HUD PWA markup
│   ├── app.js                   # Speech engine, barge-in, auth modal, telemetry & workflows
│   ├── style.css                # Responsive mobile HUD styling
│   ├── manifest.json            # PWA web manifest
│   └── sw.js                    # Legacy cache/SW cleanup worker
│
├── scripts/
│   ├── generate_cert.py         # Self-signed TLS cert generator for iOS HTTPS
│   ├── manual_test_v3.py        # Live Windows command verification script
│   ├── test_action_direct.py    # Direct OpenAppAction smoke check
│   └── test_launch.py           # Windows UWP/Edge launch diagnostics
│
├── docs/
│   └── siri_shortcuts_guide.md  # Step-by-step Apple Siri Shortcuts & Tailscale guide
│
└── tests/                       # Automated pytest suite
```

---

## Installation & Configuration

### 1. Prerequisites

- **Windows 10 or Windows 11** (desktop actions & screen capture rely on Win32 APIs)
- **Python 3.12+**

### 2. Clone & Install Dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your own secrets:

```powershell
Copy-Item .env.example .env
```

Generate a strong token for `JARVIS_API_KEY`:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Key settings in `.env`:

| Variable | Description | Default |
|---|---|---|
| `JARVIS_API_KEY` | Bearer token required for remote requests (`/command`, `/voice`, quick commands) | `""` *(fail-closed 503 remotely)* |
| `JARVIS_REQUIRE_AUTH_LOCAL` | Require `JARVIS_API_KEY` on `127.0.0.1` / `localhost` | `false` |
| `JARVIS_RATE_LIMIT_PER_MINUTE` | Max requests per minute per client IP on protected routes | `60` |
| `JARVIS_LLM_API_KEY` | Gemini or OpenAI-compatible API key | `""` *(uses deterministic fallback)* |
| `JARVIS_LLM_BASE_URL` | Empty for native Gemini; set URL for OpenAI / Groq / Ollama / OpenRouter | `""` |
| `JARVIS_LLM_MODEL` | Model identifier (e.g. `gemini-2.5-flash`, `gpt-4o-mini`) | `gpt-4o-mini` |
| `JARVIS_TAILSCALE_WINDOWS_IP` | Optional Tailscale IP for Windows host CORS & `/status` | `""` |
| `JARVIS_TAILSCALE_IPHONE_IP` | Optional Tailscale IP for iPhone CORS & `/status` | `""` |
| `JARVIS_HOST` / `JARVIS_PORT` / `JARVIS_HTTPS_PORT` | Server bind address and ports | `0.0.0.0` / `8000` / `8443` |

### 4. Generate Local HTTPS Certificate (Required for iOS Safari Microphone)

```powershell
python scripts/generate_cert.py
```

This creates `certs/jarvis.crt` and `certs/jarvis.key` (ignored by Git). On your iPhone, visit `http://<YOUR_PC_IP>:8000/cert` to install and trust the certificate profile, then open `https://<YOUR_PC_IP>:8443/phone/`.

### 5. Run JARVIS

```powershell
.\.venv\Scripts\python.exe main.py
```

- **Swagger API Docs**: `http://127.0.0.1:8000/docs`
- **Phone HUD PWA**: `https://<YOUR_PC_IP>:8443/phone/` (tap the `🔑` icon in the header to save your `JARVIS_API_KEY` on mobile)
- **HTTP-only mode** (no TLS / local dev): `JARVIS_HTTPS_PORT=0 .\.venv\Scripts\python.exe main.py`

---

## API Overview

| Method | Endpoint | Auth Required | Description |
|---|---|---|---|
| `GET` | `/health` | No | Lightweight liveness probe |
| `GET` | `/status` | No | Version, uptime, registered actions/targets, LLM/TTS/auth status, quick commands |
| `POST` | `/command` | Remote (`Bearer` / `X-JARVIS-API-KEY`) | Dispatch an explicit allowlisted action + target |
| `POST` | `/voice` | Remote (`Bearer` / `X-JARVIS-API-KEY`) | Process natural language via AIPlanner + return Edge-TTS base64 MP3 |
| `GET` | `/api/quick-commands` | No | List predefined Quick Command workflows |
| `POST` | `/api/quick-commands/{command_id}` | Remote (`Bearer` / `X-JARVIS-API-KEY`) | Execute a deterministic Quick Command workflow |

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

---

## Remote Access & Siri Shortcuts

For remote access outside your local Wi-Fi, connect both your Windows PC and iPhone over a private [Tailscale](https://tailscale.com/) network (no public port forwarding required). See [docs/siri_shortcuts_guide.md](docs/siri_shortcuts_guide.md) for Apple Shortcuts setup instructions.
