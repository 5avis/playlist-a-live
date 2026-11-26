import json
import os
import re
from ytmusicapi import YTMusic, OAuthCredentials

DEFAULT_PLAYLIST_ID = "PLQZ2bR5J0yDY"


def get_playlist_id() -> str:
    """Return the configured YouTube playlist ID, falling back safely if env var is empty."""
    return (os.getenv("YT_PLAYLIST_ID") or DEFAULT_PLAYLIST_ID).strip()


def clean_name(text: str) -> str:
    """Normalize track titles and artist names for duplicate detection."""
    if not text:
        return ""
    t = re.sub(r"\(.*?\)", "", text)
    t = re.sub(r"\[.*?\]", "", t)
    t = re.sub(r"\|.*", "", t)
    t = re.sub(r"ft\..*|feat\..*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"[^a-zA-Z0-9\s]", "", t)
    return " ".join(t.split()).strip().lower()


def _load_oauth_credentials() -> tuple[str, str] | None:
    """Load OAuth client_id and client_secret from environment variables or oauth_credentials.json."""
    client_id = (os.getenv("YTM_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("YTM_CLIENT_SECRET") or "").strip()
    if client_id and client_secret:
        return client_id, client_secret

    for path in ("oauth_credentials.json", "playlist-a-live.json"):
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            block = data.get("installed") or data.get("web") or data
            cid = (block.get("client_id") or "").strip()
            csec = (block.get("client_secret") or "").strip()
            if cid and csec:
                return cid, csec

    return None


def _is_valid_json_file(path: str) -> bool:
    """Check that a credential JSON file exists and is non-empty valid JSON."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return isinstance(data, dict) and len(data) > 0
    except (json.JSONDecodeError, OSError):
        return False


def get_ytmusic(require_auth: bool = False) -> YTMusic:
    """Initialize YTMusic using OAuth (preferred, auto-refreshing) or browser session cookies."""
    if _is_valid_json_file("oauth.json"):
        creds = _load_oauth_credentials()
        if creds:
            client_id, client_secret = creds
            yt = YTMusic(
                "oauth.json",
                oauth_credentials=OAuthCredentials(client_id=client_id, client_secret=client_secret),
            )
            print("✅ Using OAuth session (oauth.json)")
            return yt
        if require_auth:
            raise RuntimeError(
                "oauth.json found, but YTM_CLIENT_ID/YTM_CLIENT_SECRET (or oauth_credentials.json) are missing."
            )

    if _is_valid_json_file("browser.json"):
        yt = YTMusic("browser.json")
        print("✅ Using browser session (browser.json)")
        return yt

    if require_auth:
        raise RuntimeError(
            "No valid authentication found (oauth.json or browser.json). "
            "Run `python yt_auth.py` and update GitHub Secrets."
        )

    print("ℹ️  Using public session (no login required for search)")
    return YTMusic()


def verify_playlist_ownership(yt: YTMusic, playlist_id: str) -> dict:
    """Fetch the target playlist and ensure the current session owns/can edit it."""
    playlist = yt.get_playlist(playlist_id)
    tracks = playlist.get("tracks", [])
    has_set_video_ids = any(bool(t.get("setVideoId")) for t in tracks)

    # YouTube sets owned=False and omits setVideoId when cookies/tokens are expired or logged out.
    if not playlist.get("owned") or (tracks and not has_set_video_ids):
        raise RuntimeError(
            "YouTube Music authentication is expired or logged out (owned=False). "
            "Run `python yt_auth.py` to generate fresh credentials (OAuth recommended) and update GitHub Secrets."
        )
    return playlist
