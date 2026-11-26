import json
import os
import re
from pathlib import Path
import requests
from ytmusicapi import OAuthCredentials, YTMusic
from ytmusicapi.auth.oauth import RefreshingToken

DEFAULT_PLAYLIST_ID = "PLQZ2bR5J0yDY"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"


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


def load_oauth_credentials() -> tuple[str, str] | None:
    """Load OAuth client_id and client_secret from env vars or local credential JSON files."""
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
    """Check that a credential JSON file exists and contains a non-empty JSON object."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return isinstance(data, dict) and len(data) > 0
    except (json.JSONDecodeError, OSError):
        return False


class YouTubeDataClient:
    """Official YouTube Data API v3 playlist client backed by auto-refreshing Google OAuth."""

    def __init__(self, token_path: str, client_id: str, client_secret: str):
        with open(token_path, "r", encoding="utf-8") as f:
            tok = json.load(f)

        creds = OAuthCredentials(client_id=client_id, client_secret=client_secret)
        self._token = RefreshingToken(
            credentials=creds,
            _local_cache=Path(token_path),
            access_token=tok["access_token"],
            refresh_token=tok["refresh_token"],
            scope=tok["scope"],
            token_type=tok["token_type"],
            expires_at=tok.get("expires_at", 0),
            expires_in=tok.get("expires_in", 0),
        )
        self._session = requests.Session()
        self._session.timeout = 30

    def _headers(self) -> dict[str, str]:
        # Accessing self._token.access_token automatically refreshes it via refresh_token if expired.
        return {
            "Authorization": f"Bearer {self._token.access_token}",
            "Accept": "application/json",
        }

    def _request(self, method: str, endpoint: str, **kwargs) -> dict:
        resp = self._session.request(method, f"{YT_API_BASE}/{endpoint}", headers=self._headers(), timeout=30, **kwargs)
        if resp.status_code >= 400:
            raise RuntimeError(f"YouTube Data API error {resp.status_code} on {endpoint}: {resp.text}")
        return resp.json() if resp.text else {}

    def verify_ownership(self, playlist_id: str) -> dict:
        """Verify the authenticated Google account owns the target playlist."""
        channels = self._request("GET", "channels", params={"part": "id,snippet", "mine": "true"})
        my_channel_ids = {c["id"] for c in channels.get("items", [])}
        if not my_channel_ids:
            raise RuntimeError("No YouTube channel found for the authenticated OAuth account.")

        pl_data = self._request("GET", "playlists", params={"part": "snippet,contentDetails", "id": playlist_id})
        items = pl_data.get("items", [])
        if not items:
            raise RuntimeError(f"Playlist '{playlist_id}' not found or inaccessible.")

        pl_item = items[0]
        owner_channel_id = pl_item["snippet"]["channelId"]
        if owner_channel_id not in my_channel_ids:
            raise RuntimeError(
                f"Playlist '{playlist_id}' is owned by channel {owner_channel_id}, not your account ({my_channel_ids})."
            )
        return pl_item

    def get_playlist_tracks(self, playlist_id: str) -> list[dict]:
        """Fetch all tracks in the playlist via paginated YouTube Data API v3 requests."""
        tracks = []
        page_token = None
        while True:
            params = {
                "part": "snippet,contentDetails",
                "playlistId": playlist_id,
                "maxResults": 50,
            }
            if page_token:
                params["pageToken"] = page_token

            data = self._request("GET", "playlistItems", params=params)
            for item in data.get("items", []):
                sn = item.get("snippet", {})
                vid = sn.get("resourceId", {}).get("videoId")
                if not vid:
                    continue
                raw_owner = sn.get("videoOwnerChannelTitle") or "Unknown"
                artist = re.sub(r"\s*-\s*Topic$", "", raw_owner).strip() or "Unknown"
                tracks.append({
                    "track_id": vid,
                    "item_id": item["id"],
                    "track_name": sn.get("title", "Unknown"),
                    "artist": artist,
                    "duration_sec": 210,
                })

            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return tracks

    def remove_tracks(self, playlist_id: str, items: list[dict]) -> None:
        """Delete specific playlistItem entries by their unique playlistItemId."""
        for entry in items:
            item_id = entry.get("item_id")
            if item_id:
                self._request("DELETE", "playlistItems", params={"id": item_id})

    def add_tracks(self, playlist_id: str, video_ids: list[str]) -> None:
        """Insert videos into the playlist one by one via YouTube Data API v3."""
        for vid in video_ids:
            payload = {
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": vid},
                }
            }
            self._request("POST", "playlistItems", params={"part": "snippet"}, json=payload)


class YTMusicBrowserClient:
    """Fallback playlist client using ytmusicapi browser session cookies."""

    def __init__(self, browser_path: str):
        self._yt = YTMusic(browser_path)

    def verify_ownership(self, playlist_id: str) -> dict:
        playlist = self._yt.get_playlist(playlist_id)
        tracks = playlist.get("tracks", [])
        has_set_ids = any(bool(t.get("setVideoId")) for t in tracks)
        if not playlist.get("owned") or (tracks and not has_set_ids):
            raise RuntimeError(
                "Browser session cookies expired (owned=False). "
                "Switch to permanent Google OAuth (`python yt_auth.py` -> Option 1) or refresh browser.json."
            )
        return playlist

    def get_playlist_tracks(self, playlist_id: str) -> list[dict]:
        playlist = self._yt.get_playlist(playlist_id)
        tracks = []
        for item in playlist.get("tracks", []):
            vid = item.get("videoId")
            if not vid:
                continue
            artists = item.get("artists")
            artist = artists[0]["name"] if (artists and len(artists) > 0) else "Unknown"
            tracks.append({
                "track_id": vid,
                "item_id": item.get("setVideoId", ""),
                "track_name": item.get("title", "Unknown"),
                "artist": artist,
                "duration_sec": item.get("duration_seconds") or 210,
            })
        return tracks

    def remove_tracks(self, playlist_id: str, items: list[dict]) -> None:
        payload = [{"videoId": e["track_id"], "setVideoId": e["item_id"]} for e in items if e.get("item_id")]
        if payload:
            self._yt.remove_playlist_items(playlist_id, payload)

    def add_tracks(self, playlist_id: str, video_ids: list[str]) -> None:
        if video_ids:
            self._yt.add_playlist_items(playlist_id, video_ids, duplicates=False)


def get_search_client() -> YTMusic:
    """Return an unauthenticated YTMusic client for zero-quota trending song search."""
    return YTMusic()


def get_playlist_client(require_auth: bool = True):
    """Return an authenticated playlist client, preferring auto-refreshing OAuth."""
    if _is_valid_json_file("oauth.json"):
        creds = load_oauth_credentials()
        if creds:
            client_id, client_secret = creds
            print("✅ Using permanent Google OAuth (YouTube Data API v3)")
            return YouTubeDataClient("oauth.json", client_id, client_secret)
        if require_auth:
            raise RuntimeError(
                "oauth.json found, but YTM_CLIENT_ID/YTM_CLIENT_SECRET (or oauth_credentials.json) are missing."
            )

    if _is_valid_json_file("browser.json"):
        print("✅ Using browser session (browser.json)")
        return YTMusicBrowserClient("browser.json")

    if require_auth:
        raise RuntimeError(
            "No valid authentication found (oauth.json or browser.json). "
            "Run `python yt_auth.py` and update GitHub Secrets."
        )
    return None
