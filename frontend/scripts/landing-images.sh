#!/usr/bin/env bash
# Rebuild the landing page's responsive images (FR-WEB-06) from Unsplash 4K masters.
# Needs curl and ImageMagick 7 with AVIF and WebP. Credits: docs/image-credits.md.
set -euo pipefail
out="$(cd "$(dirname "$0")/.." && pwd)/public/img/landing"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
mkdir -p "$out"
declare -A PHOTOS=(
  [day-ethiopia]=av4IfCZG8Ic
  [night-us]=qLypTcjzTmA
  [physician]=BsboLMESZg8
  [safety]=MFSEP2g4YS0
)
for name in "${!PHOTOS[@]}"; do
  # unsplash.com/photos/<id>/download serves the original under the Unsplash License.
  curl -fsSL "https://unsplash.com/photos/${PHOTOS[$name]}/download?force=true" -o "$tmp/$name.jpg"
  for w in 640 1280 1920 3840; do
    convert "$tmp/$name.jpg" -strip -resize "${w}x" -quality 78 -sampling-factor 4:2:0 -interlace JPEG "$out/$name-$w.jpg"
    convert "$tmp/$name.jpg" -strip -resize "${w}x" -quality 72 "$out/$name-$w.webp"
    convert "$tmp/$name.jpg" -strip -resize "${w}x" -quality 55 "$out/$name-$w.avif"
  done

# First-screen photo supplied by the team (not on Unsplash): pass its path as HERO_SRC.
if [[ -n "${HERO_SRC:-}" ]]; then
  for w in 640 1280; do
    convert "$HERO_SRC" -strip -resize "${w}x" -quality 84 -sampling-factor 4:2:0 -interlace JPEG "$out/hero-team-$w.jpg"
    convert "$HERO_SRC" -strip -resize "${w}x" -quality 80 "$out/hero-team-$w.webp"
    convert "$HERO_SRC" -strip -resize "${w}x" -quality 62 "$out/hero-team-$w.avif"
  done
fi
done
