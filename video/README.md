# Currency Volatility - Does It Travel? video scripts

These scripts made the videos for data542.com/forex. Each one draws every frame with matplotlib and encodes with ffmpeg.

## What's here

| File | What it makes |
| --- | --- |
| `explainer_v2.py` | The 38-second explainer on the site (`forex/fx-explainer.mp4`). Peso line, then strip, then map, then the 2008 crisis, then the map resuming to March 2010. |
| `explainer_v1.py` | The first 19.5-second explainer, kept as version 1. |
| `posters.py` | The three opening-image options. Option 3 (`posters/poster3.png`) became `forex/fx-explainer.jpg`. |
| `render_map_video.py` | The 88-second monthly map video on the forex page (`forex/fx-volatility-map.mp4`). |
| `data/` | The inputs: world map shapes, the currency to country table, and two data snapshots. |
| `videos/` | The finished explainers, version 1 and version 2. Kept on disk, not in git. |

## Requirements

- Python 3 with numpy, pandas, matplotlib, and Pillow.
- ffmpeg on the path.
- The Inter font for the explainers. The scripts load it from `/usr/share/fonts/opentype/inter/`. On a Mac, change those three paths to wherever Inter is installed. Without it, matplotlib falls back to its default font and the text spacing will shift.

## Running

Run each script from any folder. The scripts find `data/` next to themselves.

Explainers:

    python3 explainer_v2.py stills out_stills s1:5.0 s3:4.0 s5:4.5   # check a few frames first
    python3 explainer_v2.py render out_v2                            # one mp4 per scene, then joined

The joined file is `out_v2/currency-volatility-explainer-v2.mp4`. Scene names and lengths are in `SCENES`, and the captions are in `CAP`, near the top of each script.

Opening images:

    python3 posters.py        # writes posters/poster1.png to poster3.png

Map video:

    python3 render_map_video.py fx-volatility-map.mp4

Optional arguments: frames per month (default 3) and a month limit for quick tests, for example `python3 render_map_video.py test.mp4 3 12`.

## Data

The snapshots in `data/` are the ones the current videos were made from:

- `fx_map_monthly.csv` (Nov 30, 2026) feeds both explainers.
- `fx_relvol_monthly.csv` (Nov 29, 2026) feeds the map video. It uses the 21-day window.

To refresh, download the current files from the pipeline's CloudFront endpoint and replace the copies in `data/`:

- https://d3cvgm8x8vl6fr.cloudfront.net/fx/fx_map_monthly.csv
- https://d3cvgm8x8vl6fr.cloudfront.net/fx/fx_relvol_monthly.csv

Both are rebuilt every morning by the `fx-ingest` Lambda, which writes to `s3://data542-lake/fx/`.

`world.geojson` is the world country shapes. Antarctica is dropped in the scripts.

## Notes

- Everything is drawn at 1920x1080, 30 frames per second, with H.264 at CRF 18.
- The explainer timing is in each scene's `draw()` branch, in seconds within that scene.
- Before republishing a new explainer to the site, bump the `?v=` on the poster in `index.html` and `forex/index.html`, because the site caches images for a week.
