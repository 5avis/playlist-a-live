import os
import sys
import pandas as pd
from yt_client import get_playlist_client, get_playlist_id

YOUR_PLAYLIST_ID = get_playlist_id()

try:
    client = get_playlist_client(require_auth=True)
    print(f"🎯 Target Playlist: {YOUR_PLAYLIST_ID}\n")
    client.verify_ownership(YOUR_PLAYLIST_ID)
except Exception as e:
    print(f"❌ {e}", file=sys.stderr)
    sys.exit(1)

if not os.path.exists("decisions.csv") or os.path.getsize("decisions.csv") == 0:
    print("ℹ️  decisions.csv is empty. Playlist is already optimal.")
    sys.exit(0)

try:
    decisions = pd.read_csv("decisions.csv")
except pd.errors.EmptyDataError:
    print("ℹ️  No decision columns to parse. Playlist is already optimal.")
    sys.exit(0)

if decisions.empty:
    print("ℹ️  No decisions to process. Playlist is already optimal.")
    sys.exit(0)

to_remove_rows = decisions[decisions["action"] == "REMOVE"]
to_add_rows = decisions[decisions["action"] == "ADD"]

print(f"➖ Songs marked for removal: {len(to_remove_rows)}")
print(f"➕ Songs marked for addition: {len(to_add_rows)}\n")

# 1. Execute REMOVALS first (clears space and removes duplicates)
if not to_remove_rows.empty:
    print("🗑️  Executing song removals...")
    items_to_remove = []

    for _, row in to_remove_rows.iterrows():
        item_id = str(row.get("set_video_id", "")).strip()
        vid = str(row.get("track_id", "")).strip()
        if item_id and item_id != "nan" and vid and vid != "nan":
            items_to_remove.append({"track_id": vid, "item_id": item_id})

    if len(items_to_remove) < len(to_remove_rows):
        live_tracks = client.get_playlist_tracks(YOUR_PLAYLIST_ID)
        vids_to_del = set(to_remove_rows["track_id"].tolist())
        for track in live_tracks:
            if track["track_id"] in vids_to_del and track["item_id"]:
                entry = {"track_id": track["track_id"], "item_id": track["item_id"]}
                if entry not in items_to_remove:
                    items_to_remove.append(entry)

    if items_to_remove:
        try:
            client.remove_tracks(YOUR_PLAYLIST_ID, items_to_remove)
            print(f"✅ Successfully removed {len(items_to_remove)} tracks (including any duplicates)!")
        except Exception as e:
            print(f"❌ Error removing tracks: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        print("ℹ️  No matching items needed deletion.")
else:
    print("ℹ️  Zero removals needed.")

# 2. Execute ADDITIONS
if not to_add_rows.empty:
    print("\n➕ Executing song additions...")
    to_add_ids = to_add_rows["track_id"].tolist()
    try:
        client.add_tracks(YOUR_PLAYLIST_ID, to_add_ids)
        print(f"✅ Successfully added {len(to_add_ids)} new qualifying tracks!")
        for _, row in to_add_rows.iterrows():
            print(f"   + {row['track_name']} — {row['artist']}")
    except Exception as e:
        print(f"❌ Error adding songs: {e}", file=sys.stderr)
        sys.exit(1)
else:
    print("ℹ️  Zero additions needed.")

# 3. Final Verification
print("\n🔍 Verifying final playlist status...")
final_tracks = client.get_playlist_tracks(YOUR_PLAYLIST_ID)
print(f"🎉 Final Playlist Count: {len(final_tracks)} / 50 songs!")
if len(final_tracks) > 50:
    print("⚠️  Warning: Playlist slightly exceeded 50, trimming excess...")
    excess = final_tracks[50:]
    excess_removals = [
        {"track_id": t["track_id"], "item_id": t["item_id"]}
        for t in excess
        if t.get("item_id")
    ]
    if excess_removals:
        client.remove_tracks(YOUR_PLAYLIST_ID, excess_removals)
        print("✅ Trimmed back to exact 50 songs.")

print("\n🎉 Playlist sync completed successfully!")
