#!/usr/bin/env python3
"""Build web display copies and an album manifest from a curated Dropbox album folder.

Input: a local copy of Dropbox/Photos/<category>/<album>/ laid out the way the review
platform leaves it:

    <src>/Best/...           Dean's best
    <src>/...                Dean's keeps
    <src>/<Section>/Best/... extra section best (e.g. Chris)
    <src>/<Section>/...      extra section keeps
    <src>/tags.csv, <src>/<Section>/tags.csv

Output (in --out):
    <slug>/w/<id>.jpg   web image, 2000 px long edge, EXIF stripped
    <slug>/t/<id>.jpg   grid thumbnail, 640 px long edge
    <slug>/v/<id>.mp4   720p H.264 SDR, faststart (videos only)
    <slug>.json         manifest for /gallery/; copy to data/albums/

Config keys: slug, title, date, group, location, utc_offset_hours, media_base
(public R2 URL), download_all (Dropbox folder link, dl=1), originals
({"<relative Dropbox path>": "<shared link with dl=1>"}), no_download (true hides
downloads, only when Dean asks for it), sections.

Only files listed with status best/keep in tags.csv are published. Anything
else (or anything in a _Rejects tree) is skipped.

Usage:
    python3 build_album.py --src DIR --out DIR --config album.config.json
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta

from PIL import Image, ImageOps

IMG_EXT = {".jpg", ".jpeg", ".png", ".heic"}
VID_EXT = {".mov", ".mp4", ".m4v"}
WEB_LONG = 2000
THUMB_LONG = 640


def slugify(name):
    s = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    return s


def read_tags(path):
    """Return {filename: {status, tags}} from either tags.csv flavour."""
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = (row.get("file") or row.get("filename") or "").strip()
            if not name:
                continue
            tags = row.get("album_tags") or row.get("tags") or ""
            out[name] = {
                "status": (row.get("status") or "").strip().lower(),
                "tags": [t.strip() for t in re.split(r"[;,]", tags) if t.strip()],
                "note": (row.get("note") or "").strip(),
            }
    return out


def taken_at(name, utc_offset_hours):
    """Local capture time from the filename (iPhone local names or Pixel UTC names)."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2}) (\d{2})\.(\d{2})\.(\d{2})", name)
    if m:
        return datetime(*map(int, m.groups()))
    m = re.match(r"PXL_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})", name)
    if m:
        return datetime(*map(int, m.groups())) + timedelta(hours=utc_offset_hours)
    return None


def build_image(src, web, thumb):
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        w, h = im.size
        for path, long_edge, q in ((web, WEB_LONG, 72), (thumb, THUMB_LONG, 72)):
            if os.path.exists(path):
                continue
            c = im.copy()
            c.thumbnail((long_edge, long_edge), Image.LANCZOS)
            # No exif= argument: Pillow writes no EXIF, so GPS and camera data are gone.
            c.save(path, "JPEG", quality=q, optimize=True, progressive=True)
        return w, h


def probe(src):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,color_transfer:stream_side_data=rotation:format=duration",
         "-of", "json", src], capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    st = d["streams"][0]
    rot = 0
    for sd in st.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    w, h = st["width"], st["height"]
    if abs(rot) == 90:
        w, h = h, w
    return w, h, float(d["format"]["duration"]), st.get("color_transfer", "")


def build_video(src, out_mp4, poster_web, poster_thumb):
    w, h, dur, transfer = probe(src)
    hdr = transfer in ("arib-std-b67", "smpte2084")
    # Scale so the short edge is 720 (portrait 720x1280, landscape 1280x720).
    scale = "scale='if(gt(iw,ih),-2,720)':'if(gt(iw,ih),720,-2)'"
    if hdr:
        vf = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
              "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p," + scale)
    else:
        vf = scale + ",format=yuv420p"
    if not os.path.exists(out_mp4):
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:v:0", "-map", "0:a:0?",
             "-vf", vf, "-r", "30", "-c:v", "libx264", "-preset", "slow", "-crf", "26", "-maxrate", "2000k", "-bufsize", "4000k",
             "-profile:v", "high", "-c:a", "aac", "-b:a", "128k", "-ac", "2",
             "-map_metadata", "-1", "-movflags", "+faststart", out_mp4], check=True)
    if not os.path.exists(poster_web):
        t = min(1.0, dur / 3)
        tmp = poster_web + ".png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", out_mp4,
                        "-frames:v", "1", tmp], check=True)
        build_image(tmp, poster_web, poster_thumb)
        os.remove(tmp)
    vw, vh, vdur, _ = probe(out_mp4)
    return vw, vh, round(dur, 1)


def collect(folder, tags, utc_offset):
    """Return (best, rest) lists of (path, name, status, tags) for one section folder."""
    best, rest = [], []
    for sub, bucket in (("Best", best), ("", rest)):
        d = os.path.join(folder, sub) if sub else folder
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            p = os.path.join(d, name)
            ext = os.path.splitext(name)[1].lower()
            if not os.path.isfile(p) or ext not in IMG_EXT | VID_EXT:
                continue
            t = tags.get(name)
            if not t or t["status"] not in ("best", "keep"):
                print(f"  skip (not best/keep in tags.csv): {name}", file=sys.stderr)
                continue
            bucket.append((p, name, t))
    key = lambda x: (taken_at(x[1], utc_offset) or datetime.max, x[1])
    return sorted(best, key=key), sorted(rest, key=key)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    cfg = json.load(open(a.config))
    slug = cfg["slug"]
    off = cfg.get("utc_offset_hours", 0)
    base = os.path.join(a.out, slug)
    for d in ("w", "t", "v"):
        os.makedirs(os.path.join(base, d), exist_ok=True)

    sections_out = []
    for sec in cfg["sections"]:
        folder = os.path.join(a.src, sec.get("folder", ""))
        tags = read_tags(os.path.join(folder, "tags.csv"))
        best, rest = collect(folder, tags, off)
        for part, items in (("best", best), ("rest", rest)):
            if not items:
                continue
            entries = []
            for path, name, t in items:
                stem = os.path.splitext(name)[0]
                iid = slugify(f"{sec['id']}-{stem}")
                ext = os.path.splitext(name)[1].lower()
                ta = taken_at(name, off)
                e = {"id": iid, "file": name,
                     "dropbox": "/".join(x for x in (sec.get("folder", ""), "Best" if part == "best" else "", name) if x),
                     "taken": ta.strftime("%Y-%m-%dT%H:%M:%S") if ta else None,
                     "tags": t["tags"]}
                orig = cfg.get("originals", {}).get(e["dropbox"])
                if orig and not cfg.get("no_download"):
                    e["original"] = orig
                web = os.path.join(base, "w", iid + ".jpg")
                thumb = os.path.join(base, "t", iid + ".jpg")
                if ext in VID_EXT:
                    print(f"  video {name}", file=sys.stderr)
                    w, h, dur = build_video(path, os.path.join(base, "v", iid + ".mp4"), web, thumb)
                    e.update(type="video", w=w, h=h, duration=dur)
                else:
                    print(f"  image {name}", file=sys.stderr)
                    w, h = build_image(path, web, thumb)
                    e.update(type="image", w=w, h=h)
                entries.append(e)
            if sec.get("split_best", False):
                title = sec["best_title"] if part == "best" else sec["rest_title"]
                sections_out.append({"id": f"{sec['id']}-{part}", "title": title, "items": entries})
            else:
                for e in entries:
                    e["best"] = part == "best"
                if sections_out and sections_out[-1]["id"] == sec["id"]:
                    sections_out[-1]["items"].extend(entries)
                else:
                    sections_out.append({"id": sec["id"], "title": sec["title"], "items": entries})

    album = {k: cfg[k] for k in ("slug", "title", "date", "location", "group", "intro") if k in cfg}
    album["media_base"] = cfg.get("media_base", "")
    album["download_all"] = "" if cfg.get("no_download") else cfg.get("download_all", "")
    album["sections"] = sections_out
    with open(os.path.join(a.out, slug + ".json"), "w") as f:
        json.dump(album, f, indent=1)
    n = sum(len(s["items"]) for s in sections_out)
    print(f"{n} items -> {a.out}/{slug}.json", file=sys.stderr)


if __name__ == "__main__":
    main()
