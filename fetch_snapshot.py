"""
Manual One-Time Read-Only Snapshot Script.
Run this ONLY when you want to download a fresh local snapshot file
from Viraj Enterprises Firebase (strictly HTTP GET — zero writes/deletes).
The Streamlit app (app.py) itself does NOT connect to Firebase at all.
"""

import json
import os
from datetime import datetime, timezone, timedelta
from firestore_readonly import fetch_collection_readonly

IST = timezone(timedelta(hours=5, minutes=30))
SNAPSHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "snapshots")
LATEST_PATH = os.path.join(SNAPSHOT_DIR, "latest_snapshot.json")


def take_snapshot() -> str:
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)
    collections = ["items", "invoices", "customers", "expenses", "salesmen", "settings"]
    data = {
        "_meta": {
            "captured_at_ist": datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST"),
            "captured_iso": datetime.now(IST).isoformat(),
            "source": "viraj-enterprises-pos (Read-Only Snapshot)",
        }
    }
    for col in collections:
        docs = fetch_collection_readonly(col)
        data[col] = docs
        print(f"Fetched {col}: {len(docs)} records")

    with open(LATEST_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    dated_name = f"snapshot_{datetime.now(IST).strftime('%Y-%m-%d')}.json"
    dated_path = os.path.join(SNAPSHOT_DIR, dated_name)
    with open(dated_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"\nSaved offline snapshot to: {LATEST_PATH}")
    return LATEST_PATH


if __name__ == "__main__":
    take_snapshot()
