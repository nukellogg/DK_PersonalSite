# Photo albums (pilot)

Albums live at `/gallery/<slug>` (served by `gallery/index.html`, which reads
`data/albums/<slug>.json`). Web copies live in Cloudflare R2; originals stay in
Dropbox (`Photos/<category>/<album>/`, where category is Travel, Family Photos, Bike Trips, Project Photos, Other or Non-Public).

1. Download the curated album folder from Dropbox (Best/, keeps, extra sections, tags.csv).
2. `python3 tools/photos/build_album.py --src <folder> --out <scratch> --config tools/photos/album.<name>.json`
   Images: 2000 px long edge, EXIF (incl. GPS) stripped. Videos: 720p H.264, HDR tone-mapped to SDR, faststart.
   Only files marked best/keep in tags.csv are published.
3. `R2_ACCESS_KEY_ID=... R2_SECRET_ACCESS_KEY=... python3 tools/photos/upload_r2.py --out <scratch> --slug <slug> --bucket <bucket>`
   (keys from the environment only, never committed).
4. Set `media_base` (public R2 URL) and optional `download_all` / `originals` in the config, rebuild, copy `<scratch>/<slug>.json` to `data/albums/`.
5. To hide downloads for an album, set `"no_download": true` (only when Dean asks for it).

## Migrated albums (2026-12, replaces the Google Photos links)

`migrate_album.py` turns a folder (a Dropbox trip folder or a Google Takeout album
folder) into a site album in one step:

    python3 tools/photos/migrate_album.py --src DIR --slug qatar-2014 --title "Qatar" \
        --date "March  2014" --place "Doha, Qatar" --source "<where the originals are>" --upload

- All media lives on R2 under `<slug>/`: `w/` 2000 px, `t/` 480 px thumbnails and video
  posters, `v/` 720p videos, `o/` full-resolution originals with every trace of location removed
  (`clean_jpeg`: EXIF GPS, XMP, and the Live Photo clip that Dropbox hides in its JPGs; served with
  `Content-Disposition: attachment` for the lightbox's download button).
- The repo gets only `photos/<slug>/index.html` (built from `album_template.html`, using the
  shared `photos/_shared/album.css` and `album.js`) and the manifest in `tools/photos/albums/`.
- Highlights (about 8) are picked automatically: sharp, well exposed, colourful photos spread
  across the album's timeline, skipping near-duplicates. Edit `hl` in the page data to change.
- For albums chosen in the Photo review page (from Dec 2026), pass `--highlights 0 --best "a.jpg,b.jpg"`:
  exactly the photos marked Best become the Highlights strip, and All Photos below shows every
  photo in the order taken. With no Best photos, the page has no strip.
- To show a small tag on a photo (such as where it was taken), add `"cap": "Mali 2010"` to its item in
  `tools/photos/albums/<slug>.json` and run `write_page` again.
- `--no-download` hides the download button (only when Dean asks for it).
- After the page is live, set the album's URL in the Sheet's Photos tab to
  `https://www.deankarlan.com/photos/<slug>/`.
