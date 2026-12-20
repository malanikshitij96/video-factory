r"""
Run once on your laptop to let the factory use your Google account for YouTube uploads and one
Drive folder. It opens a Google sign-in page in your browser; afterwards it prints three values
to paste into GitHub (Settings > Secrets and variables > Actions > New repository secret).

  1. In Google Cloud, make an OAuth client of type "Desktop app" and download its JSON file.
  2. pip install google-auth-oauthlib
  3. python setup/get_google_token.py path\to\client_secret.json

The printed refresh token is a key to your YouTube channel: paste it into GitHub only, never into
chat, a document or a file in either repository.
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

# Only two permissions: upload videos to your channel, and touch only the Drive files and folders
# the factory makes itself. No Gmail, no other Drive files, no deleting or editing your videos.
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/drive.file",
]

if len(sys.argv) != 2:
    sys.exit(__doc__)
client = json.load(open(sys.argv[1]))["installed"]
flow = InstalledAppFlow.from_client_secrets_file(sys.argv[1], SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
print("\nPaste these three into GitHub secrets:\n")
print("GOOGLE_CLIENT_ID      =", client["client_id"])
print("GOOGLE_CLIENT_SECRET  =", client["client_secret"])
print("GOOGLE_REFRESH_TOKEN  =", creds.refresh_token)
