"""Persist the latest read-only monitor result and a bounded history."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
latest_path = DATA / "latest.json"
history_path = DATA / "history.json"

latest = json.loads((ROOT / "monitor-result.json").read_text(encoding="utf-8"))
latest["github_run_id"] = os.getenv("GITHUB_RUN_ID", "")
latest["github_run_number"] = os.getenv("GITHUB_RUN_NUMBER", "")
latest_path.write_text(json.dumps(latest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

try:
    history = json.loads(history_path.read_text(encoding="utf-8"))
except (FileNotFoundError, json.JSONDecodeError):
    history = []

existing = {(item.get("github_run_id"), item.get("route"), item.get("timestamp_utc")) for item in history}
for result in latest.get("results", []):
    item = dict(result)
    item["github_run_id"] = latest["github_run_id"]
    item["github_run_number"] = latest["github_run_number"]
    key = (item["github_run_id"], item.get("route"), item.get("timestamp_utc"))
    if key not in existing:
        history.append(item)
history = history[-500:]
history_path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"Saved latest result and {len(history)} history rows.")
