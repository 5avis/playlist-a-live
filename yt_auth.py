import json
import re
import sys
from ytmusicapi import OAuthCredentials, YTMusic
from ytmusicapi.auth.browser import initialize_headers, sapisid_from_cookie
from ytmusicapi.auth.oauth import RefreshingToken
from ytmusicapi.helpers import get_authorization


from yt_client import YouTubeDataClient, get_playlist_id, load_oauth_credentials


def setup_oauth() -> None:
    """Create permanent auto-refreshing oauth.json + oauth_credentials.json."""
    print("\n🔐 Permanent Google OAuth Setup (Never Expires Like Cookies)")
    print("-" * 60)

    existing = load_oauth_credentials()
    if existing:
        client_id, client_secret = existing
        print("✅ Found existing OAuth credentials in folder.")
    else:
        print("Prerequisite (1-time, 100% free in Google Cloud Console):")
        print("1. Open https://console.cloud.google.com/apis/library/youtube.googleapis.com")
        print("   and click ENABLE on 'YouTube Data API v3'.")
        print("2. Go to APIs & Services -> OAuth consent screen -> Publish App (or add yourself as Test User).")
        print("   (Tip: Publishing to 'Production' prevents Google's 7-day test token expiration.)")
        print("3. Go to Credentials -> Create Credentials -> OAuth client ID")
        print("   -> Application type: 'TVs and Limited Input devices'.\n")

        client_id = input("Enter Google OAuth Client ID: ").strip()
        client_secret = input("Enter Google OAuth Client Secret: ").strip()
        if not client_id or not client_secret:
            print("❌ Client ID and Client Secret are required.")
            sys.exit(1)

    credentials = OAuthCredentials(client_id=client_id, client_secret=client_secret)
    RefreshingToken.prompt_for_token(credentials, open_browser=True, to_file="oauth.json")

    with open("oauth_credentials.json", "w", encoding="utf-8") as f:
        json.dump({"client_id": client_id, "client_secret": client_secret}, f, indent=2)

    yt_data = YouTubeDataClient("oauth.json", client_id, client_secret)
    pl = yt_data.verify_ownership(get_playlist_id())
    print(f"\n✅ OAuth verified! Playlist '{pl['snippet']['title']}' is owned by your account.")
    print("✅ Saved oauth.json and oauth_credentials.json (both gitignored).")


def setup_browser_curl() -> None:
    """Create browser.json from a copied DevTools 'Copy as cURL' command or raw cookie."""
    print("\n🌐 Quick Browser Session Setup (Paste 'Copy as cURL' from music.youtube.com)")
    print("-" * 60)
    print("1. Open https://music.youtube.com (logged in) -> F12 -> Network tab.")
    print("2. Right-click 'browse' or 'verify_session' -> Copy -> Copy as cURL.")
    print("3. Paste it below, then press Enter and Ctrl+D:\n")

    lines = []
    while True:
        try:
            lines.append(input())
        except EOFError:
            break
    raw = "\n".join(lines).strip()

    cookie_match = re.search(r"(?:-b|--cookie|-H\s+['\"]cookie:)\s*['\"]([^'\"]+)['\"]", raw, re.IGNORECASE)
    if cookie_match:
        cookie = cookie_match.group(1)
    elif "SAPISID=" in raw or "__Secure-3PAPISID=" in raw:
        cookie = raw
    else:
        print("❌ Could not find cookies in the pasted text. Please paste the full 'Copy as cURL' output.")
        sys.exit(1)

    authuser_match = re.search(r"x-goog-authuser:\s*(\d+)", raw, re.IGNORECASE)
    authuser = authuser_match.group(1) if authuser_match else "0"

    origin = "https://music.youtube.com"
    sapisid = sapisid_from_cookie(cookie)
    headers = dict(initialize_headers())
    headers["cookie"] = cookie
    headers["x-goog-authuser"] = authuser
    headers["authorization"] = get_authorization(f"{sapisid} {origin}")
    headers["origin"] = origin

    with open("browser.json", "w", encoding="utf-8") as f:
        json.dump(headers, f, indent=4)

    yt = YTMusic("browser.json")
    pl = yt.get_playlist("PLQZ2bR5J0yDY")
    if not pl.get("owned"):
        print("⚠️  Warning: browser.json saved, but playlist owned=False. Ensure you copied from the owning account.")
    else:
        print(f"\n✅ Browser session verified! Playlist '{pl.get('title')}' owned=True")


def main() -> None:
    print("=" * 60)
    print("YouTube Music Authentication Setup")
    print("=" * 60)
    print("1) Permanent Google OAuth (Recommended — auto-refreshes forever)")
    print("2) Quick Browser cURL (Temporary — cookies expire after ~2-4 weeks)")
    choice = input("\nChoose option [1/2]: ").strip()

    if choice == "1":
        setup_oauth()
    elif choice == "2":
        setup_browser_curl()
    else:
        print("❌ Invalid choice. Please enter 1 or 2.")
        sys.exit(1)


if __name__ == "__main__":
    main()
