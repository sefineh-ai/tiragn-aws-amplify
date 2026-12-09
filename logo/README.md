# Tiragn brand

**Logo (FR-WEB-08).** The logo is a 24-hour dial in Ethiopian time:
- The **teal** arc (`#025672`) is the day shift, 08:00 to 20:00, read by radiologists in Ethiopia.
- The **orange** arc (`#f47230`) is the night shift, 20:00 to 08:00, read by radiologists in the United States.
- The hands show **2 a.m.**, the hour Tiragn is built for: an Emergency case uploaded at night still gets read.

| File | Use |
| --- | --- |
| `tiragn-logo.svg` / `tiragn-logo-dark.svg` | Full logo (dial + Tiragn + ጥራኝ) on light / dark backgrounds. Text is outlined, so no fonts are needed. |
| `tiragn-mark.svg` / `tiragn-mark-dark.svg` | Dial alone, light / dark backgrounds |
| `tiragn-app-icon.svg` | Dial on a teal tile: favicon, app icons, social avatars |

Each SVG has PNG copies with a transparent background: logos at 2400 and 600 px wide (`tiragn-logo-2400.png`, `tiragn-logo-600.png`, and the `-dark` versions), and marks and the app icon at 1024 and 256 px.

To regenerate every file in this folder (SVG and PNG), plus `frontend/public/favicon.svg`, `logo-mark*.svg` and the PNG icons, run `python3 scripts/logo.py` from `frontend/`. Do not edit the SVGs by hand.

**Colors.** Brand `#025672`, dark `#013d51`, tint `#e8f3f6`, night `#f47230`, day on dark `#7cc7dd`.

**Type.** Plus Jakarta Sans for headings and the wordmark, Inter for body text, Noto Sans Ethiopic for Amharic (FR-WEB-07).

**Clear space and size.** Keep clear space around the logo of at least half the dial's height. Don't show the dial smaller than 16 px, or the full logo shorter than 28 px.
