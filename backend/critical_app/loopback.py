"""Local web and API origins selected by the workspace launcher."""

from os import environ


WEB_PORT = int(environ.get("CRITICALCARE_WEB_PORT", "3000"))
API_PORT = int(environ.get("CRITICALCARE_API_PORT", "8765"))
WEB_URL = f"http://127.0.0.1:{WEB_PORT}"
API_URL = f"http://127.0.0.1:{API_PORT}"
WEB_ORIGINS = [WEB_URL, f"http://localhost:{WEB_PORT}"]
LOCAL_ORIGINS = {*WEB_ORIGINS, API_URL, f"http://localhost:{API_PORT}"}
