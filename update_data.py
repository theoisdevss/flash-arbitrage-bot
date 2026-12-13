"""Persist the latest read-only monitor result and bounded route history."""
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

existing = {
    (
        item.get("github_run_id"),
        item.get("comparison_type", "aggregate"),
        item.get("route"),
        item.get("buy_dex"),
        item.get("sell_dex"),
        item.get("timestamp_utc"),
    )
    for item in history
}


def add_history_row(result: dict, comparison_type: str) -> None:
    item = dict(result)
    item["comparison_type"] = comparison_type
    item["github_run_id"] = latest["github_run_id"]
    item["github_run_number"] = latest["github_run_number"]
    key = (
        item["github_run_id"],
        comparison_type,
        item.get("route"),
        item.get("buy_dex"),
        item.get("sell_dex"),
        item.get("timestamp_utc"),
    )
    if key not in existing:
        history.append(item)
        existing.add(key)


for result in latest.get("results", []):
    add_history_row(result, "aggregate")

for group in latest.get("cross_dex_comparisons", []):
    for result in group.get("comparisons", []):
        add_history_row(result, "cross_dex")

for result in latest.get("triangle_comparisons", []):
    add_history_row(result, "triangle")

history = history[-1000:]
history_path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"Saved latest result and {len(history)} history rows.")
