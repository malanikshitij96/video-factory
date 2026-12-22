# Video Factory

Turns an approved storyboard into a finished vertical explainer video, with no one at the keyboard:
a cloned voice, animated brand scenes, burned-in captions and music, built on free GitHub machines.
Finished videos go to Google Drive, then to YouTube (private upload with captions and a publish
time) and Instagram (a Reel posted by a daily timer).

This repository holds only the factory's design and code. Scripts, voice samples, music and videos
live in a separate private repository and in Drive, and the run logs show only video numbers,
step names and timings.

- `pipeline/` turns a storyboard into a video: `scenes_build.py`, `voice_clone.py`, `render.py`, `assemble.py`
- `factory/` the cloud steps: Drive, YouTube and Instagram, `run.py` that GitHub calls, and `status.py`, which adds a line to the tracker's status file (in the private repository) after each step
- `.github/workflows/` build, publish to YouTube, post to Instagram, renew the Instagram sign-in, leak check
- `setup/` one-time setup helpers and the leak check

Everything used is free: GitHub Actions on public repositories, Google Drive and the YouTube Data
API, Meta's Instagram API with Instagram Login, and open-source tools (Manim, Chatterbox,
faster-whisper, FFmpeg). Fonts: Plus Jakarta Sans (SIL Open Font License).
