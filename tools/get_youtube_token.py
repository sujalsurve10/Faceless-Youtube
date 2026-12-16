"""Get a YouTube refresh token on your own computer (alternative to the OAuth Playground steps in SETUP.md).

  pip install google-auth-oauthlib
  python tools/get_youtube_token.py path/to/client_secret.json

A browser opens; sign in and pick the channel you want to post to. The refresh token is printed:
save it as the GitHub secret YT_REFRESH_TOKEN_CH1 (or CH2 ... CH5). Run once per channel.
The client_secret.json must be a "Desktop app" OAuth client from the same Google Cloud project.
"""
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

flow = InstalledAppFlow.from_client_secrets_file(sys.argv[1], ["https://www.googleapis.com/auth/youtube.upload"])
creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
print("\nRefresh token (keep it secret):\n")
print(creds.refresh_token)
