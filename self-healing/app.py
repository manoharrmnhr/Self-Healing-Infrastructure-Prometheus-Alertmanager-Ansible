#!/usr/bin/env python3
"""
Webhook Receiver — Self-Healing Infrastructure
Receives Alertmanager POST requests and dispatches Ansible playbooks.
"""

import json
import logging
import os
import subprocess
import threading
import time
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify, abort

# ─── Configuration ─────────────────────────────────────────────────────────────
WEBHOOK_USERNAME  = os.getenv("WEBHOOK_USERNAME", "alertmanager")
WEBHOOK_PASSWORD  = os.getenv("WEBHOOK_PASSWORD", "changeme123")
ANSIBLE_DIR       = os.getenv("ANSIBLE_DIR", "/ansible")
LOG_FILE          = os.getenv("LOG_FILE", "/var/log/webhook-healer.log")
COOLDOWN_SECONDS  = int(os.getenv("COOLDOWN_SECONDS", "120"))   # Per alert type

# ─── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_FILE, mode="a"),
    ],
)
log = logging.getLogger("webhook-healer")

app = Flask(__name__)

# ─── Cooldown tracker (prevent alert storms) ───────────────────────────────────
_last_execution: dict[str, float] = {}
_lock = threading.Lock()


def _in_cooldown(alert_name: str) -> bool:
    with _lock:
        last = _last_execution.get(alert_name, 0)
        if time.time() - last < COOLDOWN_SECONDS:
            return True
        _last_execution[alert_name] = time.time()
        return False


# ─── Basic-auth decorator ──────────────────────────────────────────────────────
def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.authorization
        if not auth or auth.username != WEBHOOK_USERNAME or auth.password != WEBHOOK_PASSWORD:
            log.warning("Unauthorized webhook request from %s", request.remote_addr)
            abort(401, description="Unauthorized")
        return f(*args, **kwargs)
    return decorated


# ─── Alert → playbook mapping ──────────────────────────────────────────────────
ACTION_MAP = {
    "restart_nginx":     "playbooks/restart_nginx.yml",
    "investigate_cpu":   "playbooks/investigate_cpu.yml",
    "investigate_memory":"playbooks/investigate_memory.yml",
    "disk_cleanup":      "playbooks/disk_cleanup.yml",
    "escalate":          "playbooks/escalate.yml",
}


def run_playbook(playbook_path: str, extra_vars: dict) -> tuple[int, str, str]:
    """Run an Ansible playbook and return (returncode, stdout, stderr)."""
    cmd = [
        "ansible-playbook",
        "-i", os.path.join(ANSIBLE_DIR, "inventory/hosts.ini"),
        os.path.join(ANSIBLE_DIR, playbook_path),
        "--extra-vars", json.dumps(extra_vars),
        "-v",
    ]
    log.info("Executing: %s", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return result.returncode, result.stdout, result.stderr


def handle_alert(alert: dict) -> dict:
    """Process a single alert and trigger remediation if needed."""
    alert_name = alert.get("labels", {}).get("alertname", "unknown")
    status      = alert.get("status", "firing")
    action      = alert.get("labels", {}).get("action", "")
    instance    = alert.get("labels", {}).get("instance", "unknown")

    log.info("Processing alert: %s | status=%s | action=%s | instance=%s",
             alert_name, status, action, instance)

    if status != "firing":
        log.info("Alert %s resolved — no action needed.", alert_name)
        return {"alert": alert_name, "status": "resolved", "action": "none"}

    if not action or action not in ACTION_MAP:
        log.warning("No action mapped for alert %s (action=%s)", alert_name, action)
        return {"alert": alert_name, "status": "no_action", "reason": "unknown action"}

    if _in_cooldown(alert_name):
        log.info("Alert %s is in cooldown — skipping playbook.", alert_name)
        return {"alert": alert_name, "status": "cooldown_skipped"}

    playbook = ACTION_MAP[action]
    extra_vars = {
        "alert_name":  alert_name,
        "alert_host":  instance,
        "alert_time":  datetime.utcnow().isoformat(),
        "severity":    alert.get("labels", {}).get("severity", "unknown"),
    }

    rc, stdout, stderr = run_playbook(playbook, extra_vars)
    outcome = "success" if rc == 0 else "failed"

    log.info("Playbook %s finished — rc=%d outcome=%s", playbook, rc, outcome)
    if rc != 0:
        log.error("STDERR: %s", stderr)

    return {
        "alert":    alert_name,
        "action":   action,
        "playbook": playbook,
        "outcome":  outcome,
        "rc":       rc,
    }


# ─── Routes ───────────────────────────────────────────────────────────────────
@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "timestamp": datetime.utcnow().isoformat()})


@app.route("/alert", methods=["POST"])
@require_auth
def receive_alert():
    if not request.is_json:
        abort(400, description="Content-Type must be application/json")

    payload = request.get_json()
    alerts  = payload.get("alerts", [])

    if not alerts:
        return jsonify({"status": "no_alerts"}), 200

    log.info("Received %d alert(s) from Alertmanager", len(alerts))

    results = []
    # Run playbooks in background threads so webhook returns quickly
    def worker(alert):
        r = handle_alert(alert)
        results.append(r)

    threads = [threading.Thread(target=worker, args=(a,), daemon=True) for a in alerts]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)  # Give threads 10s max; playbooks continue async

    return jsonify({"status": "accepted", "count": len(alerts), "results": results}), 200


@app.route("/status", methods=["GET"])
@require_auth
def status():
    with _lock:
        cooldowns = {
            k: {"last_run": datetime.utcfromtimestamp(v).isoformat(),
                "seconds_remaining": max(0, int(COOLDOWN_SECONDS - (time.time() - v)))}
            for k, v in _last_execution.items()
        }
    return jsonify({"cooldowns": cooldowns, "cooldown_window_s": COOLDOWN_SECONDS})


if __name__ == "__main__":
    log.info("Starting Webhook Healer on :5001")
    app.run(host="0.0.0.0", port=5001, threaded=True)
