#!/usr/bin/env bash
# Checks every video's steps and saves status.json and the tracker page (README.md) on the "status" branch of the
# owner's PRIVATE content repository, replacing the branch's one commit. Used by the hourly check and by each
# 20-minute pass of the scheduler. Needs WRITE_TOKEN (STATUS_TOKEN) and PRIVATE_REPO. Prints only a short result.
set -uo pipefail
out="${RUNNER_TEMP:-/tmp}/status-out"
rm -rf "$out" && mkdir -p "$out"
python -m factory.check_posts --out "$out/status.json" --page "$out/README.md" || { echo "Status check failed"; exit 1; }
[ -n "${WRITE_TOKEN:-}" ] || { echo "No STATUS_TOKEN secret: status not saved"; exit 1; }
cd "$out" && git init -q -b status && git add status.json README.md
git -c user.name="video-factory" -c user.email="video-factory@users.noreply.github.com" commit -q -m "Status check"
git push -q -f "https://x-access-token:${WRITE_TOKEN}@github.com/${PRIVATE_REPO}.git" status 2>/dev/null \
  || { echo "Status not saved: STATUS_TOKEN can't write to the private repository"; exit 1; }
echo "status saved"
