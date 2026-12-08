#!/usr/bin/env bash
# Official Blender 4.2 LTS (has the OpenImageDenoise denoiser the Ubuntu package lacks) into /opt/blender.
set -euo pipefail
sudo apt-get install -y -qq libxi6 libxxf86vm1 libxfixes3 libxrender1 libgl1 libegl1 libxkbcommon0 libsm6 xz-utils >/dev/null
if [ ! -x /opt/blender/blender ]; then
  base=https://download.blender.org/release/Blender4.2
  file=$(curl -fsSL "$base/" | grep -o 'blender-4\.2\.[0-9]*-linux-x64\.tar\.xz' | sort -V | uniq | tail -1)
  echo "Downloading $file"
  curl -fsSL "$base/$file" -o /tmp/blender.tar.xz
  sudo mkdir -p /opt/blender
  sudo tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1
  rm /tmp/blender.tar.xz
fi
/opt/blender/blender --version | head -1
echo "BLENDER=/opt/blender/blender" >> "$GITHUB_ENV"
