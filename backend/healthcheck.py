"""Container health check (R6): asks the backend's readiness endpoint, using the site's own host name.

Run inside the backend container: `python healthcheck.py`. Exits 0 when ready.
"""

import os
import sys
import urllib.request

host = (os.environ.get("DJANGO_ALLOWED_HOSTS") or "localhost").split(",")[0].strip() or "localhost"
port = os.environ.get("PORT") or "8000"
request = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/health/ready/", headers={"Host": host})
try:
    with urllib.request.urlopen(request, timeout=3) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:
    sys.exit(1)
