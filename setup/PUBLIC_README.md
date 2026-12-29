# Video Factory

Turns an approved storyboard into a finished vertical explainer video, with no one at the keyboard:
a cloned voice, animated brand scenes and music (no burned-in captions), built on free GitHub machines.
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

## Build targets for upcoming videos (28 December 2026)

Instructions for the next videos built; videos already posted stay as they are. These are targets for
the build, not yet code: the scene templates and code are unchanged until the screen changes are approved.

- **Length:** at most 57 seconds per video, counted from the very first frame (about 140 spoken words), planned
  that way from the first draft of the script. Before anything is made, the build estimates the longest the video
  could run (its spoken words at the slowest pace ever measured on a finished build, plus every pause, breath and
  silent screen) and does not start unless that is at most 55 seconds, 2 seconds under the limit. The finished
  video is measured again as a last check and is not saved to Ready if it runs over 57 seconds.
- **First frame:** the hook question at full size from the very first frame. No cover flash (the 0.3 to
  0.5 second title cover is dropped for upcoming videos).
- **Movement:** a new screen or a visible movement on screen every 2 to 3 seconds; no screen sits still longer.

The script rules that go with these targets are in the private content repository's
`content/SCRIPT-RULES.md`.
