"""Read-only Dexcom Share access. Never log credentials or readings."""
import os
import re
from datetime import datetime, timezone
from threading import Lock

from dotenv import load_dotenv
from pydexcom import Dexcom

load_dotenv()
_client = None
_lock = Lock()


def _dexcom():
    global _client
    if _client is None:
        username = os.getenv("DEXCOM_USERNAME") or os.getenv("Dexcom_username")
        password = os.getenv("DEXCOM_PASSWORD") or os.getenv("Dexcom_password")
        if not username or not password:
            raise RuntimeError("Missing Dexcom environment configuration")
        _client = Dexcom(username=username, password=password,
                         region=os.getenv("DEXCOM_REGION", "ous"))
    return _client


def normalize(reading):
    # WT is an epoch timestamp in milliseconds (unambiguous across time zones).
    match = re.fullmatch(r"Date\((\d+)\)", reading.json["WT"])
    if not match:
        raise ValueError("Missing measurement timestamp")
    timestamp = datetime.fromtimestamp(int(match.group(1)) / 1000, timezone.utc)
    value = reading.value
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("Invalid glucose value")
    return {
        "measured_at": timestamp.isoformat(),
        "glucose_mg_dl": value,
        "trend": str(reading.trend_description),
    }


def get_readings(minutes=1440, max_count=288):
    with _lock:
        raw = _dexcom().get_glucose_readings(minutes=minutes, max_count=max_count)
    unique = {}
    for reading in raw or []:
        record = normalize(reading)
        unique[record["measured_at"]] = record
    return sorted(unique.values(), key=lambda row: row["measured_at"])


def get_glucose_reading():
    readings = get_readings(max_count=1)
    return readings[-1] if readings else None
