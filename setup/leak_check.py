"""Fails if the public repository would hold anything private: audio, video, scripts or keys.
Run by .github/workflows/leak-check.yml on every change, and safe to run by hand: python setup/leak_check.py"""
import re
import subprocess
import sys

MEDIA = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".mp4", ".mov", ".mkv", ".webm")
PRIVATE_DIRS = ("content/", "voice/", "inbox/", "recording", "voice-clone")
KEY_SHAPES = [
    (r"AIza[0-9A-Za-z_\-]{30,}", "a Google key"),
    (r"1//0[0-9A-Za-z_\-]{30,}", "a Google sign-in token"),
    (r"GOCSPX-[0-9A-Za-z_\-]{20,}", "a Google client secret"),
    (r"gh[pousr]_[0-9A-Za-z]{30,}|github_pat_[0-9A-Za-z_]{40,}", "a GitHub key"),
    (r"\bIG[A-Za-z0-9]{100,}", "an Instagram token"),
    (r"\bEAA[A-Za-z0-9]{80,}", "a Meta token"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "a private key"),
    (r'"(exaggeration|cfg_weight|temperature)"\s*:\s*[0-9.]+', "cloned-voice settings"),
]

files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split()
problems = []
for f in files:
    low = f.lower()
    if low.endswith(MEDIA):
        problems.append(f"{f}: audio or video file")
    if any(low.startswith(d) or f"/{d}" in low for d in PRIVATE_DIRS):
        problems.append(f"{f}: private folder")
    if re.match(r"videos/(?!000-)", f):
        problems.append(f"{f}: a video's own files belong in the private content repository")
    if low.endswith((".py", ".md", ".json", ".yml", ".yaml", ".txt", ".toml", ".cfg", ".sh", ".env", "")):
        try:
            text = open(f, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        for pat, what in KEY_SHAPES:
            if re.search(pat, text):
                problems.append(f"{f}: looks like it contains {what}")
if problems:
    print("Leak check failed. These must not be in the public repository:")
    print("\n".join(f"  - {p}" for p in problems))
    sys.exit(1)
print(f"Leak check passed: {len(files)} files, nothing private.")
