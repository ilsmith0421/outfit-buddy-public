#!/usr/bin/env bash
# Renders app/icon/AppIcon.svg into the PNGs the app bundle carries (Resources/, copied to the bundle root):
#   AppIcon60x60@2x.png 120 px, AppIcon60x60@3x.png 180 px (the iPhone home screen), AppIcon1024.png 1024 px.
# Needs rsvg-convert and ImageMagick (magick). The PNGs have no alpha channel, as iOS wants for icons.
#   bash app/icon/render.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
out="$here/../OutfitBuddy/Resources"
for pair in "AppIcon60x60@2x:120" "AppIcon60x60@3x:180" "AppIcon1024:1024"; do
	name="${pair%%:*}"
	size="${pair##*:}"
	rsvg-convert -w "$size" -h "$size" "$here/AppIcon.svg" | magick png:- -background '#b4532a' -alpha remove -alpha off -strip "PNG24:$out/$name.png"
	echo "$out/$name.png"
done
