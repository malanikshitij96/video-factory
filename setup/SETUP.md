# Setting up the Video Factory (one time)

You do these steps yourself, because each one needs your own sign-in. None of them costs money.
Keep every key you create out of chat, documents and files: paste it only into GitHub's secret store.

## 1. GitHub (about 15 minutes)
1. Scripts, storyboards and post text stay in your existing **private** repository
   `Video_Generator_Project`, in a folder `content/` on its own branch, `factory-content`.
   Your cloned voice is **not** kept there or anywhere on GitHub: see step 4.
2. Create a **public** repository called `video-factory`. On your laptop, in this project, run
   `bash setup/make_public_copy.sh ../video-factory` and push that folder to the public repository.
   The script copies only the code and runs the leak check.
3. Make a read-only key for the private repository: GitHub > Settings > Developer settings >
   Fine-grained tokens > Generate. Repository access: only `Video_Generator_Project`.
   Permissions: Contents = Read-only. Expiry: one year.
4. In the public repository: Settings > Secrets and variables > Actions.
   - **Secrets**: `CONTENT_TOKEN` (the key from step 3), plus the Google and Instagram ones below.
   - **Variables**: `CONTENT_REPO` = `malanikshitij96/Video_Generator_Project`.
     `POST_TIME_IST` = your daily posting time, e.g. `18:23` (leave it out until you decide).
5. Settings > Actions > General > Fork pull request workflows: keep "Require approval for all
   outside collaborators" switched on.

## 2. Google: YouTube and Drive (about 15 minutes)
The factory uses **one sign-in of yours** that allows only two things: uploading videos to your
YouTube channel, and touching only the Drive files and folders the factory makes itself. It can't
read your Gmail or the rest of your Drive, and it can't edit or delete your videos.
(A separate robot account won't work: YouTube doesn't take uploads from one, and on a personal
Google account it has no Drive storage of its own.)

1. console.cloud.google.com > New project, e.g. "Video Factory". No billing account is needed.
2. APIs & Services > Library: switch on **YouTube Data API v3** and **Google Drive API**.
3. Google Auth Platform > Branding: app name, your email. Audience: **External**, and add your own
   Google account as a test user.
4. Still under Audience, press **Publish app** so the status reads *In production*. This matters:
   while an app is in *Testing*, Google ends its sign-in after 7 days, and the factory would stop
   every week until you signed in again. In production the sign-in keeps working. Because the app
   isn't reviewed by Google, you'll see an "unverified app" warning when you sign in: that's
   expected for your own app. Choose Advanced > continue. Only you will ever sign in to it.
5. Clients > Create client > **Desktop app**. Download its JSON file.
6. On your laptop: `pip install google-auth-oauthlib`, then
   `python setup/get_google_token.py path\to\the-file.json`. Sign in with the Google account that
   owns your YouTube channel and allow the two permissions.
7. Paste the three printed values into the public repository's secrets:
   `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`.

The factory makes a **Video Factory** folder in your Drive, with **Ready**, **Posted** and **Voice**
inside. Videos carry no burned-in captions (script rule 11). A separate caption file on YouTube would need a wider
"manage your YouTube account" permission, so it's left out.
If the factory ever says the Google sign-in failed (for example after you change your Google
password), run step 6 again and replace `GOOGLE_REFRESH_TOKEN`.

## 3. Instagram (about 20 minutes)
1. In the Instagram app: Settings > Account type and tools > Switch to professional account >
   **Creator**.
2. developers.facebook.com > My Apps > Create app > use case "Manage messaging and content on
   Instagram" (Instagram API with Instagram Login).
3. In the app: Instagram > API setup with Instagram login > add your Instagram account (it becomes
   the app's tester; accept the invitation in Instagram's settings), then **Generate token**.
4. Paste into the public repository's secrets: `IG_ACCESS_TOKEN` (the token) and `IG_USER_ID` (the
   number shown beside your account).
5. For the monthly sign-in renewal, make one more fine-grained token for the **public** repository
   with Secrets = Read and write, and save it as the secret `SECRETS_TOKEN`.

## 4. Your cloned voice (kept off GitHub)
Your voice sample and its settings are secret, so they never go into either repository.
1. **Voice sample** (`reference.wav`): on your laptop run
   `python setup/upload_voice.py path\to\the-client-file.json path\to\reference.wav`.
   It saves the clip to Drive > Video Factory > Voice. Don't share that folder.
2. **Voice settings** (temperature, exaggeration, cfg_weight and seed for Voice 4 and Voice 1):
   paste the whole settings text into the public repository's secrets as `VOICE_SETTINGS`.
   GitHub keeps secrets encrypted and hides them in logs.
3. During a build, the run copies both into a private temporary folder for the voice step only,
   deletes it straight after, and prints none of it. Nothing of your voice is saved as a GitHub
   download or cached.
4. The leak check stops any change that adds an audio file or voice settings to the public side,
   and `.gitignore` keeps `voice/` folders and voice settings files out of git on your laptop.

## 5. Music
Upload your licensed track to the private repository's `factory-content` branch as `content/music/night-drive.mp3`. Without it, the
video is built with no music.

## 6. Google's approval, only if needed
If the first YouTube test upload stays private even with a publish time, fill in the YouTube API
Services audit form (https://support.google.com/youtube/contact/yt_api_form): a personal tool that
uploads your own videos to your own channel, no other users. Attach screenshots of a run.

## How a video then runs
- You approve the script and storyboard in chat. They are saved to `Video_Generator_Project`, branch `factory-content`, folder `content/videos/<number>/`
  and the **Build video** run starts with the number only.
- The video lands in Drive > Video Factory > Ready > <number>, with its caption file and checks.
- You watch it and approve it in chat. **Publish to YouTube** uploads it as private with captions,
  the synthetic-voice label and the publish time.
- **Post to Instagram** posts the next approved video as a Reel. Its daily timer is switched on in
  `.github/workflows/post-instagram.yml` once you pick the time.
