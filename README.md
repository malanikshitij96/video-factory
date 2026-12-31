# Video Factory

Turns an approved storyboard into a finished vertical explainer video, with no one at the keyboard:
a cloned voice, animated brand scenes and music (no burned-in captions), built on free GitHub machines.
Finished videos go to Google Drive, then, after the owner's yes, to YouTube (public upload) and Instagram (a Reel),
posted by the scheduler.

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
the build; all three rules below are enforced in the code.

- **Length:** at most 57 seconds per video, counted from the very first frame, planned that way from the first
  draft of the script. Before anything is made, the build works out the longest the video could run and does not
  start unless that is at most 55 seconds (2 seconds of margin):
  - spoken words at 2.6 words a second (slower than the slowest pace ever measured on a finished video),
  - plus 0.5 s for every [pause] and 0.3 s for the breath after every screen,
  - plus every silent screen (such as the cover) at its full set length,
  - and a waterfall screen counts at least 1.5 s for each row it shows, when that is longer than its words.
  Word guide: about 125 spoken words with 12 screens and 6 pauses; fewer with more screens or pauses (about
  118 words with 20 screens and 6 pauses). The finished video is measured again as a last check and is not saved to Ready if
  it runs over 57 seconds.
- **First frame:** the hook at full size from the very first frame. No cover flash (the 0.3 to 0.5 second title
  cover is dropped for upcoming videos). Enforced (29 December 2026): before anything is made, the build stops if
  the storyboard has a cover screen or its first screen has no spoken words (storyboards of videos made before
  the rule carry `"legacy_cover": true`). The first scene is drawn with `instant_open`: everything it shows
  before any time passes is on screen, full size, on frame one, with no fade-in; later reveals still animate.
- **Movement:** a new screen or a visible movement on screen every 2 to 3 seconds; no screen sits still longer.
  Enforced (29 December 2026) before the voice: every screen is run (nothing drawn) on timings worked out from
  the script at 2.6 words a second, and the build stops if any screen would sit still more than 3 seconds
  (`MAX_STILL_SEC`), or breaks a layout or hold rule. A reveal cue on a spoken word, or a split screen, fixes it.
  After the voice, stillness is only noted in the log. Run the same checks alone, with no Drive or voice:
  `python -m factory.run preflight NNN`.

The script rules that go with these targets are in the private content repository's
`content/SCRIPT-RULES.md`.

## Workflow rules for every video

- **Module order overrides every other posting rule:** videos are posted strictly in module order, never in the
  order they become ready or approved. The order comes from the master video list, `content/VIDEO-LIST.md` in the
  private content repository: a video waits until every earlier listed video is posted (3.8 waits for 3.1 to 3.7,
  4.1 for 3.8), even ones not yet built. A video marked "dropped" in the list is skipped, so it never blocks the
  ones after it. The scheduler enforces this and logs what a waiting video is waiting for.
- **The owner is told the moment a built video lands in Drive** (Ready folder), so he can watch it straight
  away. Every build must report this as soon as the video is in Drive, not later. (Rule of 29 December 2026; the
  free notifier that will do this without a helper is still being designed.)
- A video is posted only after the owner's yes to the video and its exact post text; the scheduler then posts it
  to YouTube (public) and Instagram, checking once an hour at about half past (started by the cron-job.org timer), at least 90 minutes apart (so about 2 hours apart), 8 AM to 11 PM India time.
