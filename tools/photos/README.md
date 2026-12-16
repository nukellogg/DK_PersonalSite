# Photo albums (pilot)

Albums live at `/gallery/<slug>` (served by `gallery/index.html`, which reads
`data/albums/<slug>.json`). Web copies live in Cloudflare R2; originals stay in
Dropbox (`Photos/Trips/<album>/`).

1. Download the curated album folder from Dropbox (Best/, keeps, extra sections, tags.csv).
2. `python3 tools/photos/build_album.py --src <folder> --out <scratch> --config tools/photos/album.<name>.json`
   Images: 2000 px long edge, EXIF (incl. GPS) stripped. Videos: 720p H.264, HDR tone-mapped to SDR, faststart.
   Only files marked best/keep in tags.csv are published.
3. `R2_ACCESS_KEY_ID=... R2_SECRET_ACCESS_KEY=... python3 tools/photos/upload_r2.py --out <scratch> --slug <slug> --bucket <bucket>`
   (keys from the environment only, never committed).
4. Set `media_base` (public R2 URL) and optional `download_all` / `originals` in the config, rebuild, copy `<scratch>/<slug>.json` to `data/albums/`.
5. Anything shot at or near home: set `"no_download": true`.
