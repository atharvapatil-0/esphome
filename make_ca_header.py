"""Python 3.13+; obtain the verified TLS trust anchor for your cloud server."""
import socket
import ssl
import sys
from pathlib import Path
from urllib.parse import urlsplit

if len(sys.argv) != 2:
    sys.exit("Usage: python make_ca_header.py https://jarvis-cloud-j9o6.onrender.com")
parsed = urlsplit(sys.argv[1])
if parsed.scheme != "https" or not parsed.hostname:
    sys.exit("Supply the deployed HTTPS origin.")
host = parsed.hostname
context = ssl.create_default_context()
# Prefer public certifi trust roots to avoid pinning an intercepting local CA.
try:
    import certifi
    context = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    pass
with socket.create_connection((host, parsed.port or 443), timeout=15) as raw:
    with context.wrap_socket(raw, server_hostname=host) as tls:
        if not hasattr(tls, "get_verified_chain"):
            sys.exit("Use Python 3.13 or later (your Windows Python 3.13 works).")
        chain = tls.get_verified_chain()
        if len(chain) < 2:
            sys.exit("No verified issuer chain found.")
        pem = ssl.DER_cert_to_PEM_cert(chain[-1])
path = Path(__file__).resolve().parent / "firmware" / "JarvisCloud" / "ca_cert.h"
path.write_text('#pragma once\nstatic const char ROOT_CA[] = R"PEM(\n' + pem + ')PEM";\n')
print("Saved", path)
print("TLS verified for", host, "- regenerate if the cloud provider changes its CA.")
