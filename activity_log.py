import csv
import os
from datetime import datetime
import pandas as pd

log_file = "activity_log.csv"

# Create log file with headers if it doesn't exist
if not os.path.exists(log_file):
    with open(log_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "track_name", "artist", "action", "cluster", "popularity"])

if not os.path.exists("decisions.csv") or os.path.getsize("decisions.csv") == 0:
    print("ℹ️  No changes today — activity_log.csv unchanged.")
    raise SystemExit(0)

try:
    decisions = pd.read_csv("decisions.csv")
except pd.errors.EmptyDataError:
    print("ℹ️  No changes today — activity_log.csv unchanged.")
    raise SystemExit(0)

if decisions.empty:
    print("ℹ️  No changes today (playlist already optimal) — activity_log.csv unchanged.")
    raise SystemExit(0)

timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
rows_written = 0

with open(log_file, "a", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    for _, row in decisions.iterrows():
        writer.writerow([
            timestamp,
            row["track_name"],
            row["artist"],
            row["action"],
            row.get("cluster", "-"),
            row.get("popularity", "-"),
        ])
        rows_written += 1

print(f"📋 Activity Log — Recorded {rows_written} changes today:")
print(decisions[["action", "track_name", "artist"]].to_string(index=False))
print(f"\n✅ Saved to {log_file}")
