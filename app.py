import hmac
import os
from datetime import datetime, timezone

from flask import Flask, jsonify, request

import suger_reading

app = Flask(__name__)
# Technical freshness threshold; not a clinical alert or treatment threshold.
MAX_AGE_SECONDS = 900


@app.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def authenticated(*names):
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return False
    supplied = header[7:].encode("utf-8")
    return any(
        key and len(key) >= 32 and hmac.compare_digest(supplied, key.encode("utf-8"))
        for key in (os.getenv(name) for name in names)
    )


def age_seconds(row, now):
    return (now - datetime.fromisoformat(row["measured_at"])).total_seconds()


def unavailable():
    return jsonify(error="source_unavailable"), 503


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.get("/api/v1/readings")
def history():
    if not authenticated("DEXCOM_SYNC_TOKEN"):
        return jsonify(error="unauthorized"), 401
    try:
        rows = suger_reading.get_readings()
        now = datetime.now(timezone.utc)
        latest = rows[-1] if rows else None
        age = age_seconds(latest, now) if latest else None
        fresh = age is not None and 0 <= age <= MAX_AGE_SECONDS
        return jsonify(
            fetched_at=now.isoformat(),
            source="Dexcom Share",
            fresh=fresh,
            age_seconds=round(age) if age is not None else None,
            readings=rows,
        )
    except Exception:
        # Do not expose upstream exceptions or sensitive account data.
        return unavailable()


@app.get("/")
def glucose():
    if not authenticated("DEXCOM_DEVICE_TOKEN", "DEXCOM_SYNC_TOKEN"):
        return jsonify(error="unauthorized"), 401
    try:
        latest = suger_reading.get_glucose_reading()
        if latest is None or not 0 <= age_seconds(latest, datetime.now(timezone.utc)) <= MAX_AGE_SECONDS:
            return jsonify(error="reading_not_current"), 503
        # Preserve keys consumed by existing display clients.
        value = latest["glucose_mg_dl"]
        return jsonify(
            Glucose=value,
            Trend=latest["trend"],
            Time=latest["measured_at"],
            Status="low" if value <= 60 else "high" if value >= 250 else "ok",
        )
    except Exception:
        return unavailable()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
