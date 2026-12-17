#!/usr/bin/env bash
# Downloads the open-licence (OFL) fonts used by render.py into ./fonts
set -euo pipefail
cd "$(dirname "$0")"; mkdir -p fonts; B=https://raw.githubusercontent.com/google/fonts/main/ofl
curl -sfL -o fonts/mincho.ttf  $B/shipporimincho/ShipporiMincho-ExtraBold.ttf
curl -sfL -o fonts/bebas.ttf   $B/bebasneue/BebasNeue-Regular.ttf
curl -sfL -o fonts/mono.ttf    $B/sharetechmono/ShareTechMono-Regular.ttf
echo "fonts ready"
