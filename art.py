from __future__ import annotations

import io
import json
import logging
import math
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from core import NAVIGATOR, ROOT


def _font(size: int):
    for path in (Path(r"C:\Windows\Fonts\georgiab.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf")):
        if path.exists():
            return ImageFont.truetype(str(path), size)
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def _key(title: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", title).casefold().split())


def load_artwork_library(app_dir: Path) -> dict[str, Path]:
    asset_dir = (app_dir / "assets" / "game-art").resolve()
    manifest_path = asset_dir / "manifest.json"
    if not manifest_path.is_file():
        return {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read the artwork manifest: {error}") from error
    if not isinstance(manifest, dict) or manifest.get("version") != 1 or not isinstance(manifest.get("games"), dict):
        raise ValueError("The artwork manifest has an unsupported format.")
    artworks = {}
    for title, entry in manifest["games"].items():
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise ValueError(f"Invalid artwork entry for {title!r}.")
        relative = Path(entry["path"])
        candidate = (app_dir / relative).resolve()
        if relative.is_absolute() or not candidate.is_relative_to(asset_dir):
            raise ValueError(f"Invalid artwork path for {title!r}.")
        if not candidate.is_file():
            logging.warning("Artwork file missing for %s: %s", title, candidate)
            continue
        artworks[_key(title)] = candidate
    return artworks


def game_cover(title: str, db, size: int = 120) -> bytes | None:
    library = NAVIGATOR if (NAVIGATOR / "assets" / "game-art" / "manifest.json").is_file() else ROOT
    artwork = load_artwork_library(library).get(_key(title))
    if artwork:
        raw = artwork.read_bytes()
    else:
        row = db.execute(
            "SELECT i.content FROM images i JOIN plays p ON p.thumbnail=i.filename WHERE p.title=? LIMIT 1",
            (title,),
        ).fetchone()
        raw = row[0] if row else None
    if not raw:
        return None
    try:
        with Image.open(io.BytesIO(raw)) as opened:
            cover = ImageOps.fit(ImageOps.exif_transpose(opened).convert("RGB"), (size, size))
            output = io.BytesIO()
            cover.save(output, format="PNG")
            return output.getvalue()
    except (OSError, ValueError):
        return None


def profile_art(top: list[dict], db) -> bytes:
    cell, gap, margin = 110, 8, 18
    width = 2 * margin + 5 * cell + 4 * gap
    height = 2 * margin + 3 * cell + 2 * gap
    with Image.open(ROOT / "assets" / "cafe-detail.png") as cafe:
        image = ImageOps.fit(cafe.convert("RGB"), (width, height))
    image = Image.blend(image, Image.new("RGB", image.size, "#25140f"), 0.78)
    draw = ImageDraw.Draw(image)

    def tile(game: dict, x: int, y: int, size: int) -> None:
        raw = game_cover(game["title"], db, size)
        if raw:
            with Image.open(io.BytesIO(raw)) as cover:
                image.paste(cover.convert("RGB"), (x, y))
        else:
            draw.rectangle((x, y, x + size, y + size), fill="#745041")
            initials = "".join(word[0] for word in game["title"].split()[:3]).upper()
            draw.text((x + size // 2, y + size // 2), initials, fill="#fbe8c5",
                      font=_font(max(18, size // 5)), anchor="mm")
        draw.rectangle((x, y, x + size - 1, y + size - 1), outline="#edc876", width=3)

    if top:
        tile(top[0], margin, margin, 2 * cell + gap)
        for index, game in enumerate(top[1:10]):
            x = margin + (2 + index % 3) * (cell + gap)
            y = margin + (index // 3) * (cell + gap)
            tile(game, x, y, cell)
        title = top[0]["title"]
        size = 23
        font = _font(size)
        while size > 12 and draw.textlength(title, font=font) > 2 * cell + gap:
            size -= 1
            font = _font(size)
        draw.text((margin, margin + 2 * (cell + gap) + 10), title, fill="#fbe8c5", font=font)
        draw.text((margin, margin + 2 * (cell + gap) + 44),
                  f"{top[0]['plays']} plays  |  {top[0]['share']:.1%} influence",
                  fill="#e1b564", font=_font(17))
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def helix(top: list[dict], db) -> bytes:
    width, height = 480, max(440, len(top) * 92 + 60)
    with Image.open(ROOT / "assets" / "cafe-detail.png") as cafe:
        image = ImageOps.fit(cafe.convert("RGB"), (width, height))
    image = Image.blend(image, Image.new("RGB", image.size, "#25140f"), 0.63)
    draw = ImageDraw.Draw(image)
    for y in range(20, height - 20, 2):
        x = math.sin((y - 20) / 88) * 100
        draw.ellipse((width / 2 + x - 5, y, width / 2 + x + 5, y + 10), fill="#cf9b46")
        draw.ellipse((width / 2 - x - 5, y, width / 2 - x + 5, y + 10), fill="#e1b564")
    games = top if top else [{"title": ""} for _ in range(4)]
    for index, game in enumerate(games):
        y = 28 + index * 92
        x = int(width / 2 + math.sin(index * 1.05) * 100)
        draw.line((width / 2 - 100, y + 37, width / 2 + 100, y + 37), fill="#a87836", width=4)
        raw = game_cover(game["title"], db) if game["title"] else None
        if raw:
            try:
                with Image.open(io.BytesIO(raw)) as cover:
                    cover = ImageOps.fit(cover.convert("RGB"), (76, 76))
                image.paste(cover, (x - 38, y))
            except (OSError, ValueError):
                raw = None
        if not raw:
            draw.rounded_rectangle((x - 38, y, x + 38, y + 76), radius=7, fill="#745041", outline="#e2bb70", width=2)
            initials = "".join(word[0] for word in game["title"].split()[:3]).upper() or "?"
            draw.text((x, y + 38), initials, fill="#fbe8c5", font=_font(19), anchor="mm")
        draw.rectangle((x - 39, y - 1, x + 39, y + 77), outline="#edc876", width=2)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()
