#!/usr/bin/env python3
"""Nightfall staging API — "stage two" service for Ticket #009.

Only a valid HMAC-SHA256 challenge response signed with the reconstructed
October cohort deploy key (derived from three separate Git internals artifacts)
is accepted.
"""
import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict
from pathlib import Path

from flask import Flask, jsonify, request


def _load_flag() -> str:
    """Resolve dynamic flag from Adwa CTF env vars or injected flag files."""
    for var in ("FLAG", "ADWA_FLAG", "CHALLENGE_FLAG"):
        val = os.environ.get(var, "").strip()
        if val:
            return val
    for path in (Path("/flag"), Path("/app/flag.txt")):
        try:
            if path.is_file():
                val = path.read_text(encoding="utf-8").strip()
                if val:
                    return val
        except OSError:
            continue
    return "AdwaCTF{reverted-commit_local_dev_placeholder}"


REAL_KEY = bytes.fromhex(
    os.environ.get(
        "STAGING_KEY_HEX",
        "c7567cac46dc7328515582c8b06ae42fda2c0f7bbc47823075380190628eb6d3",
    )
)
REAL_KEY_ID = hashlib.sha256(REAL_KEY).hexdigest()[:8]
ROTATED_KEY = "nf_stg_rotated_2025_11_02_83aa19"
ROTATED_KEY_ID = hashlib.sha256(ROTATED_KEY.encode()).hexdigest()[:8]

DECOY_TOKENS = {
    "nf_stg_dev_4410ab99e1c20012",
    "nf_stg_canary_7721fe0291aa4021",
    "nf_stg_revoked_0091ac3388de1104",
    "nf_stg_fake_1111222233334444",
    "nf_stg_expired_aaaa1111bbbb2222",
}
DECOY_KEY_IDS = {
    "9b12a04e",  # canary-2025 derived decoy
    "e6eddbe3",  # nf_stg_dev_4410ab99e1c20012
    "ce636bf8",  # nf_stg_canary_7721fe0291aa4021
    "80381799",  # nf_stg_revoked_0091ac3388de1104
    "8640cc80",  # nf_stg_fake_1111222233334444
    "e9a2a6f8",  # nf_stg_expired_aaaa1111bbbb2222
}

CHALLENGE_TTL_SEC = 15
RATE_WINDOW_SEC = 60
MAX_FAILURES = 5
MAX_CHALLENGES_PER_MIN = 10
ANTICHEAT_LOCK_SEC = 300

app = Flask(__name__)

# In-memory single-use challenges and per-IP anti-cheat / rate-limit state
_challenges: dict[str, tuple[str, float]] = {}
_challenge_requests: dict[str, list[float]] = defaultdict(list)
_failures: dict[str, list[float]] = defaultdict(list)
_decoy_hits: dict[str, set[str]] = defaultdict(set)
_locked_until: dict[str, float] = {}


def _prune_state(now: float) -> None:
    expired = [cid for cid, (_, exp) in _challenges.items() if exp <= now]
    for cid in expired:
        del _challenges[cid]


def _client_ip() -> str:
    return request.remote_addr or "unknown"


def _lock_remaining(ip: str, now: float) -> int:
    until = _locked_until.get(ip, 0.0)
    if until > now:
        return max(1, int(until - now))
    return 0


def _is_rate_limited(ip: str, now: float) -> int:
    rem = _lock_remaining(ip, now)
    if rem > 0:
        return rem
    recent = [ts for ts in _failures[ip] if now - ts < RATE_WINDOW_SEC]
    _failures[ip] = recent
    if len(recent) >= MAX_FAILURES:
        _locked_until[ip] = now + RATE_WINDOW_SEC
        return RATE_WINDOW_SEC
    return 0


def _record_failure(ip: str, now: float) -> None:
    _failures[ip].append(now)


def _record_decoy_hit(ip: str, marker: str, now: float) -> bool:
    _decoy_hits[ip].add(marker)
    app.logger.warning("[ANTICHEAT] decoy credential %r submitted by %s", marker, ip)
    if len(_decoy_hits[ip]) >= 2:
        _locked_until[ip] = now + ANTICHEAT_LOCK_SEC
        return True
    return False


@app.get("/")
def index():
    return jsonify(
        service="nightfall-utils staging",
        status="ok",
        endpoints={
            "health": "GET /health",
            "challenge": "GET /v1/stage2/challenge",
            "deploy_token": "POST /v1/stage2/deploy-token",
        },
    )


@app.get("/health")
def health():
    return jsonify(status="staging-ok", build="nightfall-utils staging 2.4.0")


@app.route("/flag", methods=["GET", "POST"])
@app.route("/flag.txt", methods=["GET", "POST"])
@app.route("/admin", methods=["GET", "POST"])
@app.route("/debug", methods=["GET", "POST"])
@app.route("/.env", methods=["GET", "POST"])
@app.route("/.git/config", methods=["GET", "POST"])
@app.route("/v1/stage2/flag", methods=["GET", "POST"])
def honeypot_probe():
    ip = _client_ip()
    now = time.time()
    _locked_until[ip] = now + ANTICHEAT_LOCK_SEC
    app.logger.warning("[ANTICHEAT] honeypot path %s probed by %s", request.path, ip)
    return (
        jsonify(error="forbidden: automated probe detected; IP cooldown active"),
        429,
        {"Retry-After": str(ANTICHEAT_LOCK_SEC)},
    )


@app.get("/v1/stage2/challenge")
def get_challenge():
    now = time.time()
    _prune_state(now)
    ip = _client_ip()

    rem = _lock_remaining(ip, now)
    if rem > 0:
        return (
            jsonify(error=f"rate limit active; retry after {rem}s"),
            429,
            {"Retry-After": str(rem)},
        )

    reqs = [ts for ts in _challenge_requests[ip] if now - ts < RATE_WINDOW_SEC]
    reqs.append(now)
    _challenge_requests[ip] = reqs
    if len(reqs) > MAX_CHALLENGES_PER_MIN:
        _locked_until[ip] = now + RATE_WINDOW_SEC
        app.logger.warning("[ANTICHEAT] challenge flood from %s", ip)
        return (
            jsonify(error="too many challenge requests; cooldown active"),
            429,
            {"Retry-After": str(RATE_WINDOW_SEC)},
        )

    challenge_id = secrets.token_hex(8)
    nonce = secrets.token_hex(16)
    _challenges[challenge_id] = (nonce, now + CHALLENGE_TTL_SEC)
    return jsonify(
        challenge_id=challenge_id,
        nonce=nonce,
        expires_in=CHALLENGE_TTL_SEC,
        alg="hmac-sha256",
        context="october-2025",
    )


@app.post("/v1/stage2/deploy-token")
def stage2():
    now = time.time()
    _prune_state(now)
    ip = _client_ip()

    rem = _is_rate_limited(ip, now)
    if rem > 0:
        return (
            jsonify(error=f"rate limit exceeded; deploy-token locked for {rem}s"),
            429,
            {"Retry-After": str(rem)},
        )

    # Honeytrap check for legacy Bearer auth or rotated key_id
    auth = request.headers.get("Authorization", "")
    bearer = auth.replace("Bearer ", "").strip()
    if bearer == ROTATED_KEY:
        _record_failure(ip, now)
        return (
            jsonify(
                error=(
                    "token rotated on 2025-11-02 (incident 8841); "
                    "staging no longer accepts it"
                )
            ),
            401,
        )
    if bearer in DECOY_TOKENS:
        _record_failure(ip, now)
        if _record_decoy_hit(ip, f"bearer:{bearer[:14]}", now):
            return (
                jsonify(error="decoy credential spraying detected; cooldown active"),
                429,
                {"Retry-After": str(ANTICHEAT_LOCK_SEC)},
            )
        return jsonify(error="revoked decoy token"), 401

    body = request.get_json(silent=True) or {}
    key_id = str(body.get("key_id", "")).strip()
    challenge_id = str(body.get("challenge_id", "")).strip()
    signature = str(body.get("signature", "")).strip()

    if key_id == ROTATED_KEY_ID:
        _record_failure(ip, now)
        return (
            jsonify(
                error=(
                    "token rotated on 2025-11-02 (incident 8841); "
                    "staging no longer accepts it"
                )
            ),
            401,
        )

    if key_id in DECOY_KEY_IDS:
        _record_failure(ip, now)
        if _record_decoy_hit(ip, f"key_id:{key_id}", now):
            return (
                jsonify(error="decoy key spraying detected; cooldown active"),
                429,
                {"Retry-After": str(ANTICHEAT_LOCK_SEC)},
            )
        return jsonify(error="revoked decoy key_id"), 401

    if not challenge_id or not signature or not key_id:
        _record_failure(ip, now)
        return (
            jsonify(
                error=(
                    "missing challenge_id, key_id, or signature "
                    "(fetch a nonce from GET /v1/stage2/challenge first)"
                )
            ),
            400,
        )

    entry = _challenges.pop(challenge_id, None)
    if entry is None:
        _record_failure(ip, now)
        return jsonify(error="invalid or expired challenge_id"), 401

    nonce, exp = entry
    if exp <= now:
        _record_failure(ip, now)
        return jsonify(error="challenge expired"), 401

    if not hmac.compare_digest(key_id, REAL_KEY_ID):
        _record_failure(ip, now)
        return jsonify(error="unknown deploy key_id"), 401

    expected_sig = hmac.new(
        REAL_KEY,
        f"{challenge_id}:{nonce}:october-2025".encode(),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(signature.lower(), expected_sig.lower()):
        _record_failure(ip, now)
        return jsonify(error="invalid challenge signature"), 401

    return jsonify(
        service="nightfall-utils staging",
        note=(
            "Stage-two instruction: the reconstructed key matches the "
            "October cohort deploy key."
        ),
        flag=_load_flag(),
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5005)
