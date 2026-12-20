r"""
Run once on your laptop to put your voice sample into Drive > Video Factory > Voice, where only the
factory (signed in as you) can read it. The sample never goes into either GitHub repository.

  pip install google-auth-oauthlib requests
  python setup/upload_voice.py path\to\client_secret.json path\to\reference.wav

Use the same Desktop-app client file as setup/get_google_token.py, so the factory can read the file.
"""
import sys
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if len(sys.argv) != 3:
    sys.exit(__doc__)
flow = InstalledAppFlow.from_client_secrets_file(sys.argv[1], ["https://www.googleapis.com/auth/drive.file"])
creds = flow.run_local_server(port=0)

from factory import google_api as g  # noqa: E402

import time  # noqa: E402

g._token.update(access=creds.token, exp=time.time() + 3000)  # fresh sign-in, valid for this upload
root = g.drive_folder("Video Factory")
folder = g.drive_folder("Voice", root)
g.drive_upload(Path(sys.argv[2]), folder, "reference.wav", "audio/wav")
print("Voice sample saved to Drive > Video Factory > Voice. Keep the folder private (don't share it).")
