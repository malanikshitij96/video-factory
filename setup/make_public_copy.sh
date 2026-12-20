#!/usr/bin/env bash
# Copies only the factory's code into a new folder, ready to push to the PUBLIC repository.
# Your videos, scripts, notes and recordings stay behind in this private repository.
#   bash setup/make_public_copy.sh ../video-factory-public
set -euo pipefail
dest="${1:?give the folder for the public copy, e.g. ../video-factory-public}"
mkdir -p "$dest"
for item in .github brand pipeline factory setup assets/fonts assets/icons manim.cfg requirements.txt; do
  [ -e "$item" ] && mkdir -p "$dest/$(dirname "$item")" && cp -r "$item" "$dest/$item"
done
mkdir -p "$dest/videos" && cp -r videos/000-smoke-test "$dest/videos/" 2>/dev/null || true
cp setup/PUBLIC_README.md "$dest/README.md"
cp .gitignore "$dest/.gitignore"
(cd "$dest" && git init -q 2>/dev/null; git add -A >/dev/null; python3 setup/leak_check.py)
echo "Public copy ready in $dest. Check it, then push it to your new public repository."
