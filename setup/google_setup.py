r"""
Video Factory: one-time Google setup, run on your laptop. Needs only this one file.

  pip install google-auth-oauthlib requests
  python google_setup.py path\to\client_secret.json path\to\reference.wav

It opens a Google sign-in page in your browser. Sign in with the account that owns your YouTube
channel and allow the two permissions (upload to YouTube; only files this app makes in Drive).
Then it:
  1. saves your voice sample to Drive > Video Factory > Voice (only this app can read it there), and
  2. prints three values to paste into GitHub's secret store. Paste them only there.
"""
import json
import sys
from pathlib import Path

import requests
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/drive.file"]
DRIVE = "https://www.googleapis.com/drive/v3/files"
FOLDER = "application/vnd.google-apps.folder"

if len(sys.argv) != 3:
    sys.exit(__doc__)
client_file, voice = sys.argv[1], Path(sys.argv[2])
if not voice.is_file():
    sys.exit(f"Voice sample not found: {voice}")
client = json.load(open(client_file))["installed"]
creds = InstalledAppFlow.from_client_secrets_file(client_file, SCOPES).run_local_server(
    port=0, access_type="offline", prompt="consent")
H = {"Authorization": f"Bearer {creds.token}"}


def folder(name, parent=None):
    q = f"name = '{name}' and mimeType = '{FOLDER}' and trashed = false" + (f" and '{parent}' in parents" if parent else "")
    found = requests.get(DRIVE, headers=H, params={"q": q, "fields": "files(id)"}).json().get("files", [])
    if found:
        return found[0]["id"]
    body = {"name": name, "mimeType": FOLDER, **({"parents": [parent]} if parent else {})}
    return requests.post(DRIVE, headers=H, json=body, params={"fields": "id"}).json()["id"]


root = folder("Video Factory")
for sub in ("Ready", "Posted"):
    folder(sub, root)
vfolder = folder("Voice", root)
meta = {"name": "reference.wav", "parents": [vfolder]}
r = requests.post("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id", headers=H,
                  files={"metadata": ("m", json.dumps(meta), "application/json"),
                         "file": ("reference.wav", voice.read_bytes(), "audio/wav")})
r.raise_for_status()
print("\nVoice sample saved to Drive > Video Factory > Voice. Don't share that folder.")
print("\nNow paste these three into GitHub > video-factory > Settings > Secrets and variables > Actions:\n")
print("GOOGLE_CLIENT_ID      ", client["client_id"])
print("GOOGLE_CLIENT_SECRET  ", client["client_secret"])
print("GOOGLE_REFRESH_TOKEN  ", creds.refresh_token)
