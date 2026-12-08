#!/usr/bin/env bash
# Official Blender 4.2 LTS (has the OpenImageDenoise denoiser the Ubuntu package lacks) into /opt/blender.
# Tries several mirrors (download.blender.org sometimes 403s CI runners), then snap as a last resort.
set -uo pipefail
sudo apt-get install -y -qq libxi6 libxxf86vm1 libxfixes3 libxrender1 libgl1 libegl1 libxkbcommon0 libsm6 xz-utils >/dev/null
UA="Mozilla/5.0 (X11; Linux x86_64)"
FALLBACK=blender-4.2.23-linux-x64.tar.xz
BIN=/opt/blender/blender
if [ ! -x "$BIN" ]; then
  for base in https://mirrors.ocf.berkeley.edu/blender/release/Blender4.2 \
              https://ftp.nluug.nl/pub/graphics/blender/release/Blender4.2 \
              https://download.blender.org/release/Blender4.2; do
    file=$(curl -fsSL -A "$UA" "$base/" | grep -o 'blender-4\.2\.[0-9]*-linux-x64\.tar\.xz' | sort -V | uniq | tail -1)
    file=${file:-$FALLBACK}
    echo "Trying $base/$file"
    if curl -fsSL -A "$UA" --retry 3 "$base/$file" -o /tmp/blender.tar.xz; then
      sudo mkdir -p /opt/blender
      sudo tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1 && rm -f /tmp/blender.tar.xz && break
    fi
  done
fi
if [ ! -x "$BIN" ]; then
  echo "Mirrors failed; installing from snap"
  sudo snap install blender --channel=4.2lts/stable --classic && BIN=/snap/bin/blender
fi
"$BIN" --version | head -1 || exit 1
echo "BLENDER=$BIN" >> "$GITHUB_ENV"
