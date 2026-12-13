"""
JARVIS — Entry Point (V0.2 HTTPS)

Starts two servers:
  - HTTP  on port 8000: cert download page + redirect + local tools
  - HTTPS on port 8443: full JARVIS API + Phone PWA (Speech API requires HTTPS)

Run with:
    python main.py

Or HTTP-only (for local tools / pytest, no phone speech):
    JARVIS_HTTPS_PORT=0 python main.py

Generate the local SSL certificate first (one-time setup):
    python scripts/generate_cert.py
"""

import asyncio
import logging
import threading

import uvicorn

from config.settings import HOST, HTTPS_PORT, PORT, SSL_AVAILABLE, SSL_CERT_FILE, SSL_KEY_FILE

logger = logging.getLogger(__name__)


def _run_http():
    """HTTP server — serves the cert download page and acts as a redirect."""
    from api.server import create_app
    app = create_app()
    config = uvicorn.Config(
        app,
        host=HOST,
        port=PORT,
        log_config=None,  # Our logging is configured inside the app
    )
    server = uvicorn.Server(config)
    server.run()


def _run_https():
    """HTTPS server — required for iOS Safari Speech Recognition API."""
    from api.server import create_app
    app = create_app()
    config = uvicorn.Config(
        app,
        host=HOST,
        port=HTTPS_PORT,
        ssl_keyfile=str(SSL_KEY_FILE),
        ssl_certfile=str(SSL_CERT_FILE),
        log_config=None,
    )
    server = uvicorn.Server(config)
    server.run()


if __name__ == "__main__":
    if not SSL_AVAILABLE:
        print()
        print("=" * 60)
        print("WARNING: SSL certificate not found.")
        print("Speech Recognition on iPhone requires HTTPS.")
        print()
        print("Generate the certificate first:")
        print("  python scripts/generate_cert.py")
        print()
        print("Starting HTTP-only server (useful for local testing).")
        print("Phone microphone will NOT work until HTTPS is set up.")
        print("=" * 60)
        print()
        _run_http()
    else:
        print()
        print("=" * 60)
        print("JARVIS — Starting dual HTTP + HTTPS servers")
        print(f"  HTTP  (cert download): http://{HOST}:{PORT}")
        print(f"  HTTPS (iPhone UI):    https://{HOST}:{HTTPS_PORT}/phone/ (or https://<your-ip>:{HTTPS_PORT}/phone/)")
        print("=" * 60)
        print()

        # Run both servers concurrently using threads
        # (uvicorn.Server.run() blocks, so we need separate threads)
        http_thread  = threading.Thread(target=_run_http,  daemon=True, name="http-server")
        https_thread = threading.Thread(target=_run_https, daemon=False, name="https-server")

        http_thread.start()
        https_thread.start()
        https_thread.join()
