#!/usr/bin/env bash
# Build the edit.
#   ./build.sh                       -> uses the built-in original synthesized score
#   ./build.sh my_track.mp3 12.5     -> uses YOUR audio file, starting at 12.5 s (trimmed to the video length)
# Set EDIT_BPM to your track's tempo so the cuts land on its beat (default 128; must be 110-154 to stay 25-35 s).
set -euo pipefail
cd "$(dirname "$0")"
OUT=${OUT:-engineering_edit.mp4}
TMP=$(mktemp -d)
python3 render.py "$TMP/video.mp4"
DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$TMP/video.mp4")
if [ "${1:-}" != "" ]; then
  START=${2:-0}
  ffmpeg -y -loglevel error -ss "$START" -t "$DUR" -i "$1" -af "afade=t=in:d=0.05,afade=t=out:st=$(python3 -c "print(max(0,$DUR-1.0))"):d=1.0,loudnorm=I=-14:TP=-1" "$TMP/audio.wav"
else
  python3 music.py "$TMP/audio.wav"
fi
ffmpeg -y -loglevel error -i "$TMP/video.mp4" -i "$TMP/audio.wav" -c:v copy -c:a aac -b:a 192k -shortest "$OUT"
rm -rf "$TMP"; echo "done -> $OUT"
