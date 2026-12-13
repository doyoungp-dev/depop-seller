"""Apply a reviewed manifest: copy each kept photo into sort_image/ as <item_id>_<photo_no>.jpg."""

from __future__ import annotations

import csv
import logging
from collections.abc import Callable
from pathlib import Path

import pillow_heif
from PIL import Image, ImageOps

from . import config, db
from .config import OUTPUT_JPEG_QUALITY, OUTPUT_MAX_PX, BatchPaths
from .manifest import Row

pillow_heif.register_heif_opener()
log = logging.getLogger(__name__)


def turn_and_crop(im: Image.Image, rotate: int = 0, crop: tuple[int, int, int, int] | None = None) -> Image.Image:
    """The reviewer's Rotate, then Crop (a box in CROP_SCALE parts of the turned picture)."""
    from .manifest import CROP_SCALE

    if rotate:
        im = im.rotate(-rotate, expand=True)
    if crop:
        x, y, w, h = crop
        W, H = im.size
        box = (round(x * W / CROP_SCALE), round(y * H / CROP_SCALE),
               round((x + w) * W / CROP_SCALE), round((y + h) * H / CROP_SCALE))
        im = im.crop(box)
    return im


def convert(src: Path, dst: Path, max_px: int = OUTPUT_MAX_PX, quality: int = OUTPUT_JPEG_QUALITY,
            rotate: int = 0, crop: tuple[int, int, int, int] | None = None) -> None:
    """HEIC/JPEG/PNG -> upright RGB JPEG, long edge <= max_px, EXIF stripped, then turned `rotate`
    degrees clockwise and cut to `crop` (the reviewer's Rotate and Crop; the source is only read)."""
    with Image.open(src) as opened:
        im = turn_and_crop(ImageOps.exif_transpose(opened).convert("RGB"), rotate, crop)
        if max(im.size) > max_px:
            im.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
        im.save(dst, "JPEG", quality=quality, optimize=True)


def apply_batch(
    paths: BatchPaths,
    rows: list[Row],
    *,
    force: bool = False,
    max_px: int = OUTPUT_MAX_PX,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """Write sort_image/ and update the database. Returns the number of photos written."""
    dst = paths.sort_image
    dst.mkdir(parents=True, exist_ok=True)
    leftovers = [p for p in dst.iterdir() if p.is_file()]
    if leftovers and not force:
        raise FileExistsError(f"{dst} already contains {len(leftovers)} file(s); pass --force to replace them")
    for p in leftovers:
        p.unlink()

    kept = [r for r in rows if not r.skip]
    names = {r.raw_file: f"{r.item_id}_{r.photo_no}.jpg" for r in kept}
    for i, r in enumerate(kept, 1):
        white = paths.white / f"{r.stem}.jpg"
        convert(white if config.WHITE_BACKGROUND and white.is_file() else paths.raw / r.raw_file, dst / names[r.raw_file],
                max_px=max_px, rotate=r.rotate, crop=r.crop)
        if progress:
            progress(i, len(kept))
        if i % 25 == 0 or i == len(kept):
            log.info("converted %d/%d", i, len(kept))

    with (dst / "manifest.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["item_id", "photo_no", "view", "sorted_file", "raw_file", "taken_at"])
        for r in kept:
            w.writerow([r.item_id, r.photo_no, r.view, names[r.raw_file], r.raw_file, r.taken_at])

    conn = db.connect()
    try:
        n_items = db.replace_batch(conn, paths.batch, rows, names)
    finally:
        conn.close()
    log.info("database: %d item(s), %d photo(s) for batch %s", n_items, len(kept), paths.batch)
    return len(kept)
