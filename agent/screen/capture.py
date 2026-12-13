"""
JARVIS — Screen Capture Module (V0.4)

Provides on-demand capture of the local Windows user desktop for Gemini Vision analysis.
Guarantees:
  - NEVER captures continuously.
  - NEVER captures without an explicit user directive.
  - NEVER uses webcams or video cameras.
  - Connects to interactive default desktop via user32 before capture.
  - Resizes and compresses image to lightweight JPEG for minimal latency.
"""

import base64
import io
import logging
from typing import Tuple
from PIL import Image, ImageGrab

from actions.window import attach_to_default_desktop

logger = logging.getLogger(__name__)


def capture_screen() -> Image.Image | None:
    """
    Capture the current interactive Windows screen as a PIL Image.
    Returns None if capture fails.
    """
    try:
        # Attach calling thread to interactive Windows desktop
        attached = attach_to_default_desktop()
        logger.debug("attach_to_default_desktop returned: %s", attached)

        img = ImageGrab.grab()
        logger.info("Screen captured successfully: %s", img.size)
        return img
    except Exception as exc:
        logger.exception("Failed to capture Windows screen: %s", exc)
        return None


def capture_screen_jpeg_base64(
    max_dimensions: Tuple[int, int] = (1280, 720),
    quality: int = 75,
) -> Tuple[str | None, Tuple[int, int] | None]:
    """
    Capture screen, resize proportionally to fit within max_dimensions,
    compress to JPEG, and return (base64_string, (width, height)).
    Returns (None, None) if capture fails.
    """
    img = capture_screen()
    if img is None:
        return None, None

    try:
        # Resize proportionally to reduce bandwidth and Gemini Vision processing time
        orig_size = img.size
        img.thumbnail(max_dimensions, Image.Resampling.LANCZOS)
        actual_size = img.size

        # Convert to RGB if needed (e.g. RGBA from display)
        if img.mode != "RGB":
            img = img.convert("RGB")

        buffer = io.BytesIO()
        img.save(buffer, format="JPEG", quality=quality, optimize=True)
        b64_data = base64.b64encode(buffer.getvalue()).decode("utf-8")

        logger.info(
            "Screen compressed: original=%s, resized=%s, size=%d KB",
            orig_size, actual_size, len(b64_data) // 1024,
        )
        return b64_data, actual_size
    except Exception as exc:
        logger.exception("Failed to encode screen capture to JPEG base64: %s", exc)
        return None, None
