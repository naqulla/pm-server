"""
ParentalMonitor - Server
Receives screenshots and keystroke logs from the Agent.
Stores them and serves them to the Viewer app.
Deploy this for free on Railway.app
"""

from flask import Flask, request, jsonify, send_file, abort
from functools import wraps
import os, json, base64, hashlib, datetime, pathlib

app = Flask(__name__)

# ---------------------------------------------------------------------------
# CONFIG — Railway will set these as environment variables.
# Set them in Railway dashboard under "Variables".
# ---------------------------------------------------------------------------
SECRET_KEY   = os.environ.get("PM_SECRET_KEY", "change_this_to_a_long_random_password")
DATA_DIR     = pathlib.Path(os.environ.get("PM_DATA_DIR", "/data"))
MAX_DAYS     = int(os.environ.get("PM_MAX_DAYS", "30"))   # auto-delete after N days
# ---------------------------------------------------------------------------

SCREENSHOTS_DIR = DATA_DIR / "screenshots"
KEYLOGS_DIR     = DATA_DIR / "keylogs"

SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
KEYLOGS_DIR.mkdir(parents=True, exist_ok=True)


def require_auth(f):
    """Simple shared-secret auth. Agent and Viewer both send X-PM-Key header."""
    @wraps(f)
    def decorated(*args, **kwargs):
        key = request.headers.get("X-PM-Key", "")
        if hashlib.sha256(key.encode()).hexdigest() != \
           hashlib.sha256(SECRET_KEY.encode()).hexdigest():
            abort(401)
        return f(*args, **kwargs)
    return decorated


def timestamp_now():
    return datetime.datetime.utcnow().strftime("%Y%m%d_%H%M%S")


def purge_old_files():
    """Delete files older than MAX_DAYS."""
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=MAX_DAYS)
    for folder in [SCREENSHOTS_DIR, KEYLOGS_DIR]:
        for f in folder.iterdir():
            mtime = datetime.datetime.utcfromtimestamp(f.stat().st_mtime)
            if mtime < cutoff:
                f.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# AGENT endpoints (Agent.exe posts to these)
# ---------------------------------------------------------------------------

@app.route("/upload/screenshot", methods=["POST"])
@require_auth
def upload_screenshot():
    """
    Agent POSTs a JSON body:
    { "timestamp": "20240101_120000", "image_b64": "<base64 PNG>" }
    """
    data = request.get_json(force=True)
    ts   = data.get("timestamp", timestamp_now())
    img  = base64.b64decode(data["image_b64"])
    safe_ts = "".join(c for c in ts if c.isalnum() or c in "_-")
    path = SCREENSHOTS_DIR / f"{safe_ts}.png"
    path.write_bytes(img)
    purge_old_files()
    return jsonify({"status": "ok", "file": path.name})


@app.route("/upload/keylog", methods=["POST"])
@require_auth
def upload_keylog():
    """
    Agent POSTs a JSON body:
    { "timestamp": "20240101_120000", "text": "keystroke data..." }
    """
    data = request.get_json(force=True)
    ts   = data.get("timestamp", timestamp_now())
    text = data.get("text", "")
    safe_ts = "".join(c for c in ts if c.isalnum() or c in "_-")
    path = KEYLOGS_DIR / f"{safe_ts}.txt"
    path.write_text(text, encoding="utf-8")
    purge_old_files()
    return jsonify({"status": "ok", "file": path.name})


# ---------------------------------------------------------------------------
# VIEWER endpoints (Viewer.exe reads from these)
# ---------------------------------------------------------------------------

@app.route("/list/screenshots", methods=["GET"])
@require_auth
def list_screenshots():
    files = sorted([f.name for f in SCREENSHOTS_DIR.iterdir() if f.suffix == ".png"],
                   reverse=True)
    return jsonify(files)


@app.route("/list/keylogs", methods=["GET"])
@require_auth
def list_keylogs():
    files = sorted([f.name for f in KEYLOGS_DIR.iterdir() if f.suffix == ".txt"],
                   reverse=True)
    return jsonify(files)


@app.route("/get/screenshot/<filename>", methods=["GET"])
@require_auth
def get_screenshot(filename):
    safe = pathlib.Path(filename).name   # strip any path traversal
    path = SCREENSHOTS_DIR / safe
    if not path.exists():
        abort(404)
    return send_file(path, mimetype="image/png")


@app.route("/get/keylog/<filename>", methods=["GET"])
@require_auth
def get_keylog(filename):
    safe = pathlib.Path(filename).name
    path = KEYLOGS_DIR / safe
    if not path.exists():
        abort(404)
    return path.read_text(encoding="utf-8"), 200, {"Content-Type": "text/plain; charset=utf-8"}


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "running"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
