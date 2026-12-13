"""
JARVIS — Self-Signed Certificate Generator

Generates a self-signed TLS certificate for local HTTPS development.
The cert is valid for all detected local/Tailscale IPs and localhost.

Usage:
    python scripts/generate_cert.py

Output:
    certs/jarvis.crt   — certificate (install this on iPhone)
    certs/jarvis.key   — private key  (stays on PC only)

The certificate is valid for 825 days (iOS max for manually trusted certs).
"""

import ipaddress
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
except ImportError:
    print("ERROR: 'cryptography' package not installed.")
    print("Run: pip install cryptography")
    sys.exit(1)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

import os
import socket

# Optional explicit LAN/Tailscale IP override via environment variable
EXTRA_IP = os.getenv("JARVIS_LAN_IP", "").strip()
CERT_DIR = Path(__file__).parent.parent / "certs"
CERT_FILE = CERT_DIR / "jarvis.crt"
KEY_FILE  = CERT_DIR / "jarvis.key"

# iOS enforces a maximum certificate validity of 825 days for manually trusted certs
VALID_DAYS = 825


def get_local_ips() -> list[str]:
    ips = {"127.0.0.1"}
    if EXTRA_IP:
        ips.add(EXTRA_IP)
    try:
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            ips.add(ip)
    except Exception:
        pass
    return sorted(ips)


def generate():
    CERT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Generating RSA 2048 private key...")
    key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME,         "JARVIS Local Dev"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME,   "JARVIS"),
        x509.NameAttribute(NameOID.COUNTRY_NAME,        "FR"),
    ])

    now = datetime.now(timezone.utc)

    san_entries = [x509.IPAddress(ipaddress.IPv4Address(ip)) for ip in get_local_ips()]
    san_entries.append(x509.DNSName("localhost"))

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + timedelta(days=VALID_DAYS))
        # SAN must include the IP address — CN alone is not enough in modern browsers
        .add_extension(
            x509.SubjectAlternativeName(san_entries),
            critical=False,
        )
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )

    # Write private key (PEM)
    KEY_FILE.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    print(f"Private key written to: {KEY_FILE}")

    # Write certificate (PEM)
    CERT_FILE.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    print(f"Certificate written to:  {CERT_FILE}")

    print()
    print("=" * 60)
    print("JARVIS local HTTPS certificate generated successfully.")
    print("=" * 60)
    print()
    covered_ips = get_local_ips()
    primary_ip = next((ip for ip in covered_ips if ip != "127.0.0.1"), "localhost")
    print(f"Valid for: {VALID_DAYS} days ({now.date()} to {(now + timedelta(days=VALID_DAYS)).date()})")
    print(f"Covers IPs: {', '.join(covered_ips)}, localhost")
    print()
    print("Next steps:")
    print("  1. Start JARVIS with HTTPS: python main.py")
    print(f"  2. On your iPhone, open: http://{primary_ip}:8000/cert")
    print("  3. Follow the on-screen instructions to install the cert profile")
    print(f"  4. Then open: https://{primary_ip}:8443/phone/")


if __name__ == "__main__":
    generate()
