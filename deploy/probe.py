"""Probe only the local process. Check /api/ready externally with a scoped credential."""

import http.client
import os
from urllib.parse import urlsplit

host = urlsplit(os.environ.get("AGENTSHIELD_ORIGIN", "http://127.0.0.1:8789")).netloc
conn = http.client.HTTPConnection("127.0.0.1", 8789, timeout=3)
try:
    conn.request("GET", "/health", headers={"Host": host})
    if conn.getresponse().status != 200:
        raise SystemExit(1)
finally:
    conn.close()
