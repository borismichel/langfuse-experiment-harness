"""The external harness: a small web server around the SDK experiment run.

  GET  /                   the applet (run tab and reference tabs)
  POST /api/run            start a run from the applet            body: {"app_version": "v2"}
  GET  /api/runs           status and results of the runs started since this process began
  POST /webhook/langfuse   start a run from Langfuse's "Run experiment > via Webhook" button

Runs happen in a background thread, so both POST endpoints answer at once.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
import traceback
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import experiment

STATIC = Path(__file__).parent / "static"
RUNS: list[dict] = []
LOCK = threading.Lock()


def start_run(config: dict, *, dataset_name: str, trigger: str) -> dict:
    run = {
        "id": uuid.uuid4().hex[:8],
        "status": "running",
        "trigger": trigger,
        "dataset": dataset_name,
        "config": config,
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with LOCK:
        RUNS.insert(0, run)

    def work() -> None:
        try:
            result = experiment.run(config, dataset_name=dataset_name, trigger=trigger)
            update = {"status": "done", "result": result}
        except Exception as error:  # shown in the applet instead of lost in a thread
            traceback.print_exc()
            update = {"status": "failed", "error": f"{type(error).__name__}: {error}"}
        with LOCK:
            run.update(update)

    threading.Thread(target=work, daemon=True).start()
    return run


def signature_is_valid(header: str | None, body: bytes, secret: str) -> bool:
    """Check Langfuse's `x-langfuse-signature: t=<unix seconds>,v1=<hex hmac of "t.body">`."""
    try:
        parts = dict(part.split("=", 1) for part in (header or "").split(","))
        timestamp, given = parts["t"], parts["v1"]
    except (ValueError, KeyError):
        return False
    if abs(time.time() - int(timestamp)) > 300:
        return False
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, given)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/api/runs":
            with LOCK:
                return self._json(200, {"runs": RUNS, "dataset": experiment.DATASET_NAME})
        if self.path in ("/", "/index.html"):
            return self._send(200, "text/html; charset=utf-8", (STATIC / "index.html").read_bytes())
        if self.path == "/tokens.css":
            return self._send(200, "text/css; charset=utf-8", (STATIC / "tokens.css").read_bytes())
        self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        try:
            data = json.loads(body or b"{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "body is not JSON"})

        if self.path == "/api/run":
            run = start_run(_config(data), dataset_name=experiment.DATASET_NAME, trigger="applet")
            return self._json(202, {"run_id": run["id"]})

        if self.path == "/webhook/langfuse":
            secret = os.environ.get("LANGFUSE_WEBHOOK_SECRET")
            if secret and not signature_is_valid(self.headers.get("x-langfuse-signature"), body, secret):
                return self._json(401, {"error": "invalid signature"})
            # Langfuse sends {projectId, datasetId, datasetName, payload}; payload is the
            # config from the trigger form, as JSON or as a JSON string.
            payload = data.get("payload") or {}
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except json.JSONDecodeError:
                    return self._json(400, {"error": "payload is not JSON"})
            run = start_run(
                _config(payload),
                dataset_name=data.get("datasetName") or experiment.DATASET_NAME,
                trigger="langfuse-webhook",
            )
            return self._json(202, {"run_id": run["id"]})

        self._json(404, {"error": "not found"})

    def _json(self, status: int, data: dict) -> None:
        self._send(status, "application/json", json.dumps(data).encode())

    def _send(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def _config(data: dict) -> dict:
    version = data.get("app_version", "v1") if isinstance(data, dict) else "v1"
    return {"app_version": version if version in ("v1", "v2") else "v1"}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8787"))
    required = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL", "ANTHROPIC_API_KEY")
    missing = [name for name in required if not os.environ.get(name) or os.environ[name].endswith("...")]
    if missing:
        raise SystemExit(f"Missing settings: {', '.join(missing)}. Copy .env.example to .env and fill them in.")
    print(f"Experiment harness listening on port {port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
