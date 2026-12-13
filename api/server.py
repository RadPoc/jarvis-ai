"""
JARVIS — FastAPI Application Factory (V0.2 HTTPS)

Changes from V0.1:
  - CORSMiddleware added (restricted to local LAN origins — never wildcard)
  - Phone PWA served as static files at /phone
  - /voice route added for natural-language transcript → action dispatch
  - /cert route added for iPhone certificate installation (HTTP only)
  - HTTPS support (port 8443) — required for iOS Safari Speech Recognition
"""

import logging
import logging.handlers
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from agent.core import JarvisAgent
from api.routes import commands, health, voice, workflows
from config.settings import (
    AGENT_NAME,
    CERTS_DIR,
    CORS_ORIGINS,
    HTTPS_PORT,
    LOG_DIR,
    LOG_FILE,
    LOG_LEVEL,
    PHONE_UI_DIR,
    SSL_AVAILABLE,
    SSL_CERT_FILE,
    VERSION,
)



# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

def _configure_logging() -> None:
    """
    Configure structured logging to both console and a rotating file.
    Called once at application startup.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    log_format = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"

    handlers: list[logging.Handler] = [
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(
            LOG_FILE,
            maxBytes=5 * 1024 * 1024,  # 5 MB
            backupCount=3,
            encoding="utf-8",
        ),
    ]

    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
        format=log_format,
        datefmt=date_format,
        handlers=handlers,
    )


# ---------------------------------------------------------------------------
# Lifespan (replaces deprecated on_event)
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: setup → yield → teardown."""
    _configure_logging()
    logger = logging.getLogger(__name__)
    logger.info("Starting %s v%s …", AGENT_NAME, VERSION)

    app.state.agent = JarvisAgent()
    logger.info("%s Agent ready. Listening for commands.", AGENT_NAME)

    yield  # ← application runs here

    app.state.agent.shutdown()
    logger.info("%s Agent stopped.", AGENT_NAME)


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    app = FastAPI(
        title=f"{AGENT_NAME} Agent API",
        description=(
            "Local HTTP API for the JARVIS Windows Agent. "
            "Accepts structured commands and dispatches them to an explicit allowlist of actions."
        ),
        version=VERSION,
        lifespan=lifespan,
        redirect_slashes=False,
    )

    # -----------------------------------------------------------------------
    # CORS — V0.2
    # Restricted to known local origins. Never use allow_origins=["*"].
    # The phone PWA is served from the same origin, so same-origin requests
    # bypass CORS entirely. This list protects against cross-origin abuse.
    # -----------------------------------------------------------------------
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    # Register API routers
    app.include_router(health.router)
    app.include_router(commands.router)
    app.include_router(voice.router)
    app.include_router(workflows.router)

    # -----------------------------------------------------------------------
    # Serve the Phone PWA as static files with no-cache headers in development
    # -----------------------------------------------------------------------
    @app.middleware("http")
    async def add_no_cache_for_phone(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/phone"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    PHONE_UI_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/phone", StaticFiles(directory=str(PHONE_UI_DIR), html=True), name="phone")

    # -----------------------------------------------------------------------
    # Certificate download + installation guide
    # GET /cert             → HTML page with step-by-step iPhone instructions
    # GET /cert/download    → serves jarvis.crt directly for iPhone to install
    # -----------------------------------------------------------------------

    @app.get("/cert", response_class=HTMLResponse, include_in_schema=False)
    async def cert_install_page(request: Request) -> HTMLResponse:
        """
        Serves a mobile-friendly page guiding the user to install the
        self-signed certificate on their iPhone.
        """
        ip = request.url.hostname or "localhost"
        https_url = f"https://{ip}:{HTTPS_PORT}/phone/"
        download_url = f"http://{ip}:{request.url.port or 8000}/cert/download"

        if not SSL_AVAILABLE:
            body = """
            <p style="color:#ff4757;font-size:1.1rem;">
              ⚠ Certificate not found.<br>
              Run <code>python scripts/generate_cert.py</code> on your PC first.
            </p>"""
        else:
            body = f"""
            <p>To enable voice commands on your iPhone, JARVIS needs HTTPS.</p>
            <p>Follow these steps <strong>once</strong>:</p>
            <ol>
              <li>
                Tap the button below to download the certificate:<br><br>
                <a href="{download_url}"
                   style="display:inline-block;padding:14px 24px;background:#00d4ff;
                          color:#0a0a0f;border-radius:50px;font-weight:700;
                          text-decoration:none;font-size:1rem;">
                  ⬇ Install JARVIS Certificate
                </a>
              </li>
              <li>
                iOS will say <em>"Profile Downloaded"</em>.<br>
                Go to <strong>Settings → General → VPN &amp; Device Management</strong><br>
                and tap <strong>JARVIS Local Dev</strong> → <strong>Install</strong>.
              </li>
              <li>
                Go to <strong>Settings → General → About → Certificate Trust Settings</strong><br>
                and enable full trust for <strong>JARVIS Local Dev</strong>.
              </li>
              <li>
                Return to Safari and open:<br>
                <a href="{https_url}" style="color:#00d4ff;font-size:1rem;">{https_url}</a>
              </li>
            </ol>
            <p style="color:#6b7280;font-size:0.8rem;">
              This certificate is self-signed, valid for 825 days, and only
              trusted for this IP address. It never leaves your local network.
            </p>"""

        html = f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>JARVIS — Certificate Installation</title>
  <style>
    body {{
      font-family: -apple-system, system-ui, sans-serif;
      background: #0a0a0f; color: #e8eaf0;
      max-width: 500px; margin: 0 auto; padding: 24px 20px;
      line-height: 1.6;
    }}
    h1 {{ color: #00d4ff; font-size: 1.4rem; margin-bottom: 4px; }}
    h2 {{ color: #6b7280; font-size: 0.85rem; font-weight: 400; margin-top: 0; }}
    ol {{ padding-left: 20px; }}
    li {{ margin-bottom: 16px; }}
    code {{ background: #1c2333; padding: 2px 6px; border-radius: 4px;
             font-size: 0.85rem; }}
    hr {{ border: none; border-top: 1px solid #1c2333; margin: 20px 0; }}
  </style>
</head>
<body>
  <h1>JARVIS</h1>
  <h2>Certificate Installation Guide</h2>
  <hr>
  {body}
</body>
</html>"""
        return HTMLResponse(content=html)

    @app.get("/cert/download", include_in_schema=False)
    async def cert_download() -> FileResponse:
        """Serve the certificate file for installation on iPhone."""
        if not SSL_AVAILABLE:
            return JSONResponse(
                status_code=404,
                content={"error": "Certificate not found. Run: python scripts/generate_cert.py"},
            )
        return FileResponse(
            path=str(SSL_CERT_FILE),
            media_type="application/x-x509-ca-cert",
            filename="jarvis.crt",
        )

    # Serve certs directory for direct file access if needed
    if CERTS_DIR.exists():
        app.mount("/certs", StaticFiles(directory=str(CERTS_DIR)), name="certs")

    # Global exception handler — ensures JSON is always returned for API calls
    @app.exception_handler(Exception)
    async def global_exception_handler(request, exc: Exception) -> JSONResponse:
        logging.getLogger(__name__).exception("Unhandled exception")
        return JSONResponse(
            status_code=500,
            content={"success": False, "error": "Internal server error. Check logs for details."},
        )

    return app


app = create_app()

