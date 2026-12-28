#!/usr/bin/env python3
"""Turn a folder of photos/videos (a Dropbox trip folder or a Google Takeout album
folder) into a site album: web copies on R2 plus photos/<slug>/index.html.

R2 layout (bucket dk-photos, public base MEDIA_BASE):
    <slug>/w/<id>.jpg        2000 px long edge, no EXIF
    <slug>/t/<id>.jpg        480 px long edge grid thumbnail, no EXIF
    <slug>/t/<id>-large.jpg  video poster (2000 px)
    <slug>/v/<id>.mp4        720p H.264 web video, no metadata
    <slug>/o/<id>.<ext>      full-resolution original for the download button,
                             GPS removed (JPEG: lossless EXIF edit; HEIC -> JPEG q92;
                             video: stream copy without metadata)

Highlights are picked automatically (sharpness, contrast, colour, exposure),
spread across the album's timeline, with near-duplicates skipped.

Usage:
    python3 migrate_album.py --src DIR --slug SLUG --title T --date "July 2014"
        [--place "Doha, Qatar"] [--no-download] [--work /tmp/build] [--upload]
"""
import argparse
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

import numpy as np
from PIL import Image, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:  # HEIC files are then skipped
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build_album import build_video  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))
MEDIA_BASE = "https://pub-6f977a1c59704c2fa286ba53f360fd93.r2.dev"
IMG_EXT = {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".tif", ".tiff", ".bmp", ".dng"}
VID_EXT = {".mov", ".mp4", ".m4v", ".avi", ".3gp", ".mpg", ".mts", ".wmv"}
WEB_LONG, THUMB_LONG = 2000, 480


def slugify(s):
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower() or "x"


def takeout_meta(path):
    """Google Takeout sidecar JSON (several naming schemes)."""
    d, n = os.path.split(path)
    cands = [n + ".json", n + ".supplemental-metadata.json", os.path.splitext(n)[0] + ".json"]
    for j in os.listdir(d):
        if j.endswith(".json") and j.startswith(n[:40]) and j not in cands:
            cands.append(j)
    for c in cands:
        p = os.path.join(d, c)
        if os.path.exists(p):
            try:
                return json.load(open(p))
            except Exception:
                pass
    return {}


def open_image(path):
    """Image.open, except that an iPhone ProRAW file (.dng) opens as the full-size
    JPEG the camera stored inside it."""
    if os.path.splitext(path)[1].lower() != ".dng":
        return Image.open(path)
    import io
    import rawpy
    with rawpy.imread(path) as r:
        return Image.open(io.BytesIO(bytes(r.extract_thumb().data)))


def capture_time(path, im=None):
    if im is not None:
        try:
            ex = im.getexif()
            sub = ex.get_ifd(0x8769)
            v = sub.get(36867) or ex.get(306)
            if v:
                return datetime.strptime(str(v).strip()[:19], "%Y:%m:%d %H:%M:%S")
        except Exception:
            pass
    m = takeout_meta(path)
    ts = (m.get("photoTakenTime") or {}).get("timestamp")
    if ts:
        return datetime.fromtimestamp(int(ts), timezone.utc).replace(tzinfo=None)
    n = os.path.basename(path)
    mm = re.search(r"(\d{4})-?(\d{2})-?(\d{2})[ _T-]?(\d{2})[.:]?(\d{2})[.:]?(\d{2})", n)
    if mm:
        try:
            return datetime(*map(int, mm.groups()))
        except ValueError:
            pass
    if os.path.splitext(n)[1].lower() in VID_EXT:
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=creation_time",
                                "-of", "default=nw=1:nk=1", path], capture_output=True, text=True)
            if r.stdout.strip():
                return datetime.fromisoformat(r.stdout.strip()[:19])
        except Exception:
            pass
    return datetime.fromtimestamp(os.path.getmtime(path))


def gather(src):
    files = []
    for dp, dns, fns in os.walk(src):
        dns[:] = [d for d in dns if not d.startswith("_Rejects") and d != "SAVE-BUT-NOT-FOR-WEBSITE"]
        for f in fns:
            ext = os.path.splitext(f)[1].lower()
            if ext in IMG_EXT | VID_EXT and not f.startswith("."):
                files.append(os.path.join(dp, f))
    # Takeout keeps both "x.jpg" and "x-edited.jpg": keep the edited one.
    names = {os.path.basename(f).lower() for f in files}
    out = []
    for f in files:
        b, e = os.path.splitext(os.path.basename(f))
        if (b + "-edited" + e).lower() in names or (b + "-bearbeitet" + e).lower() in names:
            continue
        out.append(f)
    # exact duplicates
    seen, uniq = set(), []
    for f in sorted(out):
        h = hashlib.md5(open(f, "rb").read()).hexdigest()
        if h not in seen:
            seen.add(h)
            uniq.append(f)
    return uniq


def save_jpeg(im, path, long_edge, q=78):
    c = im.copy()
    c.thumbnail((long_edge, long_edge), Image.LANCZOS)
    # Keep the colour profile (iPhone photos are Display P3); no exif= means no GPS or camera data.
    c.save(path, "JPEG", quality=q, optimize=True, progressive=True,
           icc_profile=im.info.get("icc_profile"))


def jpeg_parts(b):
    """Split a JPEG into header segments [(marker, bytes)] and the picture data, up to the end of the
    main picture. Anything after that (HDR gain maps, embedded previews) is left out."""
    segs, i = [], 2
    while b[i + 1] != 0xDA:
        n = int.from_bytes(b[i + 2:i + 4], "big") + 2
        segs.append((b[i + 1], b[i:i + n]))
        i += n
    start = i
    while True:
        i = b.index(b"\xff", i)
        m = b[i + 1]
        if m == 0xD9:
            return segs, b[start:i + 2]
        i += 2 if m in (0x00, 0xFF) or 0xD0 <= m <= 0xD7 else 2 + int.from_bytes(b[i + 2:i + 4], "big")


def clean_jpeg(b):
    """The same picture, bit for bit, with no location. GPS can sit in the EXIF block, in a second EXIF
    block (iPhone ProRAW) and in the XMP block that Dropbox writes when it converts HEIC to JPG, so keep
    one EXIF block without GPS and the colour profile, and drop all other metadata."""
    import piexif
    segs, picture = jpeg_parts(b)
    ex = max((s for m, s in segs if m == 0xE1 and s[4:10] == b"Exif\0\0"), key=len, default=None)
    keep = [s for m, s in segs if not (0xE0 <= m <= 0xEF or m == 0xFE) or m == 0xEE
            or (m == 0xE0 and s[4:8] == b"JFIF") or (m == 0xE2 and s[4:15] == b"ICC_PROFILE")]
    head = b""
    if ex:
        e = piexif.load(ex[4:])
        zeroth = {k: v for k, v in e["0th"].items() if k not in (34665, 34853)}
        d = piexif.dump({"0th": zeroth, "Exif": e["Exif"]})
        if len(d) > 65533 or piexif.load(d)["GPS"]:
            raise ValueError("EXIF could not be cleaned")
        head = b"\xff\xe1" + (len(d) + 2).to_bytes(2, "big") + d
    out = b"\xff\xd8" + head + b"".join(keep) + picture
    for word in (b"GPSL", b"GPSD", b"geo:lat"):
        if word in out[:len(out) - len(picture)]:
            raise ValueError("location left in the file")
    return out


def strip_gps_original(src, dst_base, im):
    """Write the download copy without any location. Returns the extension used."""
    dst = dst_base + ".jpg"
    if os.path.splitext(src)[1].lower() in (".jpg", ".jpeg"):
        try:
            out = clean_jpeg(open(src, "rb").read())
            Image.open(io.BytesIO(out)).load()
            open(dst, "wb").write(out)
            return "jpg"
        except Exception as e:
            print(f"  re-encoding {src}: {e}", file=sys.stderr)
    ImageOps.exif_transpose(im).convert("RGB").save(dst, "JPEG", quality=92, xmp=b"", exif=b"",
                                                    icc_profile=im.info.get("icc_profile"))
    return "jpg"


def strip_video_original(src, dst_base):
    """Write the download copy: the same picture and sound, without metadata or data tracks (either can
    hold the location) and without the second sound track of new iPhones (spatial audio, a format ffmpeg
    does not know). iPhone clips that Google Photos named .mp4 are really .mov files, and a .3gp may hold
    video that only a .mov can. Returns the extension used, or None."""
    ext = os.path.splitext(src)[1].lower().lstrip(".")
    ext = {"m4v": "mp4"}.get(ext, ext)
    with open(src, "rb") as f:
        if f.read(12)[8:] == b"qt  ":
            ext = "mov"
    for e in dict.fromkeys((ext, "mov")):
        dst = dst_base + "." + e
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:v", "-map", "0:a:0?", "-c", "copy",
                            "-map_metadata", "-1", "-map_metadata:s", "-1", dst], capture_output=True)
        if r.returncode == 0:
            return e
        if os.path.exists(dst):
            os.remove(dst)
    return None


def quality(im):
    g = np.asarray(im.convert("L").resize((512, int(512 * im.height / max(im.width, 1)) or 1)), dtype=np.float32) / 255
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    sharp = np.log(lap.var() + 1e-6)
    rgb = np.asarray(im.convert("RGB").resize((128, 128)), dtype=np.float32)
    rg, yb = rgb[..., 0] - rgb[..., 1], 0.5 * (rgb[..., 0] + rgb[..., 1]) - rgb[..., 2]
    colour = np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean())
    mean = g.mean()
    return {"sharp": float(sharp), "colour": float(colour), "contrast": float(g.std()),
            "expo": float(abs(mean - 0.47)), "clip": float((g > 0.98).mean() + (g < 0.02).mean())}


def phash(im):
    g = np.asarray(im.convert("L").resize((9, 8)), dtype=np.int16)
    return (g[:, 1:] > g[:, :-1]).flatten()


def pick_highlights(items, k):
    imgs = [i for i in items if not i.get("v")]
    if not imgs or k <= 0:
        return
    # about one highlight per four photos, at most k (default 8), at least 1
    k = max(1, min(k, round(len(imgs) / 4)))
    def z(key):
        v = np.array([i["_q"][key] for i in imgs])
        return (v - v.mean()) / (v.std() + 1e-9)
    small = np.array([min(i["w"], i["h"]) < 900 for i in imgs])
    score = z("sharp") + 0.6 * z("colour") + 0.5 * z("contrast") - 4 * np.array(
        [i["_q"]["expo"] for i in imgs]) - 3 * np.array([i["_q"]["clip"] for i in imgs]) - 1.5 * small
    for i, s in zip(imgs, score):
        i["_s"] = float(s)
    chosen = []
    buckets = np.array_split(np.arange(len(imgs)), k)
    def dupe(a):
        return any((a["_h"] != c["_h"]).sum() <= 10 for c in chosen)
    for b in buckets:
        for idx in sorted(b, key=lambda j: -imgs[j]["_s"]):
            if not dupe(imgs[idx]):
                chosen.append(imgs[idx])
                break
    for i in chosen:
        i["hl"] = 1


def build(a):
    work = os.path.join(a.work, a.slug)
    for d in ("w", "t", "v", "o"):
        os.makedirs(os.path.join(work, d), exist_ok=True)
    files = gather(a.src)
    items, used = [], set()
    best = {b.strip() for b in a.best.split(",") if b.strip()}
    for f in files:
        ext = os.path.splitext(f)[1].lower()
        stem = slugify(os.path.splitext(os.path.basename(f))[0])[:60]
        iid, n = stem, 2
        while iid in used:
            iid, n = f"{stem}-{n}", n + 1
        used.add(iid)
        try:
            if ext in VID_EXT:
                when = capture_time(f)
                w, h, dur = build_video(f, os.path.join(work, "v", iid + ".mp4"),
                                        os.path.join(work, "t", iid + "-large.jpg"),
                                        os.path.join(work, "t", iid + ".jpg"))
                it = {"id": iid, "w": w, "h": h, "v": 1, "d": round(dur), "_t": when}
                if not a.no_download:
                    o = strip_video_original(f, os.path.join(work, "o", iid))
                    if o:
                        it["o"] = o
            else:
                with open_image(f) as raw:
                    # the JPEG inside a .dng has no date; the .dng itself does
                    when = capture_time(f, Image.open(f) if ext == ".dng" else raw)
                    im = ImageOps.exif_transpose(raw).convert("RGB")
                    save_jpeg(im, os.path.join(work, "w", iid + ".jpg"), WEB_LONG)
                    save_jpeg(im, os.path.join(work, "t", iid + ".jpg"), THUMB_LONG, 75)
                    it = {"id": iid, "w": im.width, "h": im.height, "_t": when,
                          "_q": quality(im), "_h": phash(im)}
                    if not a.no_download:
                        it["o"] = strip_gps_original(f, os.path.join(work, "o", iid), raw)
        except Exception as e:
            print(f"  SKIP {f}: {e}", file=sys.stderr)
            continue
        if os.path.basename(f) in best:
            it["hl"] = 1
        items.append(it)
    items.sort(key=lambda i: (i["_t"], i["id"]))
    if not best:
        pick_highlights(items, a.highlights)
    album = {"slug": a.slug, "title": a.title, "date": a.date, "place": a.place or "",
             "media": f"{MEDIA_BASE}/{a.slug}/", "download": not a.no_download,
             "source": a.source or "", "items": [
                 {k: v for k, v in i.items() if not k.startswith("_")} for i in items]}
    for i, it in zip(album["items"], items):
        i["t"] = it["_t"].strftime("%Y-%m-%dT%H:%M:%S")
    return album, work


def write_page(album):
    tpl = open(os.path.join(HERE, "album_template.html")).read()
    data = {k: album[k] for k in ("title", "media", "download")}
    data["items"] = [{k: v for k, v in i.items() if k != "t"} for i in album["items"]]
    meta = "".join(f"<span>{html.escape(x)}</span>" for x in (album["date"], album["place"]) if x)
    page = (tpl.replace("{{TITLE}}", html.escape(album["title"]))
               .replace("{{META}}", meta)
               .replace("{{DATA}}", json.dumps(data, separators=(",", ":")).replace("</", "<\\/")))
    d = os.path.join(REPO, "photos", album["slug"])
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "index.html"), "w").write(page)
    os.makedirs(os.path.join(HERE, "albums"), exist_ok=True)
    json.dump(album, open(os.path.join(HERE, "albums", album["slug"] + ".json"), "w"), indent=0)


TYPES = {".jpg": "image/jpeg", ".mp4": "video/mp4", ".mov": "video/quicktime", ".png": "image/png",
         ".avi": "video/x-msvideo", ".3gp": "video/3gpp", ".mpg": "video/mpeg", ".mts": "video/mp2t",
         ".wmv": "video/x-ms-wmv"}


def upload(work, slug):
    import boto3
    from botocore.config import Config
    from concurrent.futures import ThreadPoolExecutor
    s3 = boto3.client("s3", endpoint_url="https://e6c12d246cab71711957827e46669354.r2.cloudflarestorage.com",
                      aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
                      aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"], region_name="auto",
                      config=Config(signature_version="s3v4", retries={"max_attempts": 8},
                                    max_pool_connections=16))
    existing = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket="dk-photos", Prefix=slug + "/"):
        for o in page.get("Contents", []):
            existing[o["Key"]] = o["Size"]
    jobs = []
    for dp, _, fns in os.walk(work):
        for f in fns:
            p = os.path.join(dp, f)
            key = slug + "/" + os.path.relpath(p, work).replace(os.sep, "/")
            if existing.get(key) == os.path.getsize(p):
                continue
            ext = os.path.splitext(f)[1].lower()
            extra = {"ContentType": TYPES.get(ext, "application/octet-stream"),
                     "CacheControl": "public, max-age=31536000, immutable"}
            if key.split("/")[1] == "o":
                extra["ContentDisposition"] = f'attachment; filename="{slug}-{f}"'
            jobs.append((p, key, extra))
    with ThreadPoolExecutor(12) as ex:
        list(ex.map(lambda j: s3.upload_file(j[0], "dk-photos", j[1], ExtraArgs=j[2]), jobs))
    print(f"uploaded {len(jobs)} objects for {slug}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--date", default="")
    ap.add_argument("--place", default="")
    ap.add_argument("--source", default="", help="where the originals came from, for the record")
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--highlights", type=int, default=8,
                    help="most highlights to pick automatically; 0 = none, just photos in the order taken")
    ap.add_argument("--best", default="",
                    help="comma-separated file names marked Best in the photo review; exactly these become "
                         "the Highlights strip (nothing is picked automatically)")
    ap.add_argument("--work", default="/tmp/albums")
    ap.add_argument("--upload", action="store_true")
    a = ap.parse_args()
    album, work = build(a)
    write_page(album)
    n_v = sum(1 for i in album["items"] if i.get("v"))
    print(json.dumps({"slug": a.slug, "photos": len(album["items"]) - n_v, "videos": n_v,
                      "highlights": sum(1 for i in album["items"] if i.get("hl"))}))
    if a.upload:
        upload(work, a.slug)


if __name__ == "__main__":
    main()
