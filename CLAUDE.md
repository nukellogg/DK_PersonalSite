# Dean Karlan — Personal Website

## Site

- **URL**: https://www.deankarlan.com
- **Repo**: `nukellogg/DK_PersonalSite` on GitHub, branch `master`
- **Owner**: Dean Karlan, economics professor at Northwestern Kellogg

## Architecture

Single-page app served by **nginx in Docker** on **Azure Container Apps**.

- `index.html` — the entire SPA (all sections: bio, research, photos, USAID museum, media, etc.)
- `nginx.conf` — nginx config with routes for `/data/`, `/photos/`, `/worldcup/`, `/vote`, and SPA fallback
- `Dockerfile` — `FROM nginx:alpine`, copies static assets into the container
- `.dockerignore` — excludes `pipeline/`, `data/*.csv`, `web/`, `.github/`, `ArchiveMar2026OLDSITE/`

## Deployment

Every push to `master` triggers GitHub Actions → Docker build → push to Azure Container Registry (`ksmacr.azurecr.io/wwwdeankarlancom`) → deploy to Azure Container Apps. Takes ~2 minutes.

**Do not push broken code to master.** There is no staging branch. Test changes locally first if possible.

## Key directories

- `data/` — static JSON files (`research.json`, `photos.json`, `usaid-docs.json`, `usaid-alumni.json`). Auto-updated by Apps Script when the Google Sheet is edited. Do not hand-edit these; edit the spreadsheet instead.
- `photos/` — self-hosted photo galleries. Each album is a subdirectory (e.g., `photos/rwanda-gorillas/`) containing `index.html`, `thumb/`, and `web/` subdirectories.
- `images/` — site images (headshot, logos, etc.)
- `worldcup/` — standalone World Cup Happiness Index guide
- `apps-script/` — reference copy of the Google Apps Script that syncs sheet data to this repo
- `web/` — World Cup rankings data (auto-updated by GitHub Action)

## Data flow

Content lives in two Google Sheets:
1. **Main sheet** (Publications, Photos tabs) — linked to Dean's Google account
2. **USAID sheet** (Documents-Media, Alumni tabs)

When either sheet is edited, an Apps Script reads all tabs, converts to JSON, and commits to `data/*.json` in this repo via the GitHub API. The push triggers a deploy. There is a 5-minute debounce on the auto-trigger. Dean can also manually push via the "Website → Push to website now" menu in the spreadsheet.

**To update site content**: edit the Google Sheet, not the JSON files.

## Photo galleries

Photos are self-hosted (not Google Photos). Each album has:
- `thumb/` — 400px thumbnails for the grid
- `web/` — 2000px web-size images for the lightbox
- `index.html` — standalone gallery page matching the site's nav/style

Photos are also backed up to Cloudflare R2 (bucket `dk-photos`).

Albums migrated from Google Photos (Dec 2026 onward) keep all images and videos on R2 instead
of in the repo; the repo holds only `photos/<slug>/index.html`, which uses the shared
`photos/_shared/album.css` and `album.js`. See `tools/photos/README.md` (`migrate_album.py`).

**Privacy rules for photos**: Originals carry GPS metadata — always strip EXIF from web copies. Trips are fine to publish. Photos taken at home get the full-size download like any other. Download copies must go through `clean_jpeg` in `tools/photos/migrate_album.py`: Dropbox's JPGs of iPhone photos also hide GPS in an XMP block, and a short Live Photo clip with sound and location after the picture. Never identify people by face in alt text or captions. Never publish images of IDs, cards, passports, or prescriptions. Files in `_Rejects/` are never published.

## nginx routes

| Path | Behavior |
|------|----------|
| `/data/*` | Static JSON, 1-hour cache |
| `/photos/*` | Photo gallery pages and images |
| `/images/*` | Site images |
| `/worldcup/*` | World Cup guide |
| `/vote` | Redirects to Google Apps Script voting app |
| `/*` | Falls back to `index.html` (SPA routing) |

## Common tasks

### Edit site content (publications, photos metadata, USAID)
Edit the Google Sheet. The Apps Script auto-pushes to GitHub and triggers a deploy.

### Add a new photo album
1. Process photos: resize to 2000px (web) and 400px (thumb), strip EXIF
2. Create `photos/<album-slug>/` with `index.html`, `thumb/`, `web/`
3. The gallery HTML should match the site style (see `photos/rwanda-gorillas/` as a template)
4. Commit and push — nginx already serves `/photos/`

### Edit the site layout or styling
Edit `index.html`. The entire site is in this one file — HTML, CSS, and JS. Push to `master` to deploy.

### Add a new top-level route
1. Add the directory and files
2. Add a `COPY` line in `Dockerfile`
3. Add a `location` block in `nginx.conf`
4. Push to deploy
