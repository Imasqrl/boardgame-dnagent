from __future__ import annotations

import io
import json
import math
import sqlite3
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from bs4 import BeautifulSoup
from openpyxl import load_workbook
from bga_parser import parse_export

ROOT = Path(__file__).resolve().parent
NAVIGATOR = ROOT.parent / "board-game-navigator"


def connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS plays (
            source TEXT NOT NULL, play_id TEXT NOT NULL, title TEXT NOT NULL,
            played TEXT, player_count INTEGER, abandoned INTEGER NOT NULL DEFAULT 0,
            thumbnail TEXT, PRIMARY KEY (source, play_id)
        );
        CREATE TABLE IF NOT EXISTS metadata (
            title TEXT PRIMARY KEY COLLATE NOCASE, bgg_id INTEGER NOT NULL,
            data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS external_metadata (
            title TEXT COLLATE NOCASE NOT NULL, source TEXT NOT NULL,
            source_id TEXT NOT NULL, data TEXT NOT NULL, fetched_at TEXT NOT NULL,
            PRIMARY KEY (title, source)
        );
        CREATE TABLE IF NOT EXISTS images (
            filename TEXT PRIMARY KEY, content BLOB NOT NULL
        );
    """)
    return db


def parse_bga(content: bytes) -> list[dict]:
    html = content.decode("utf-8", errors="replace")
    parsed = parse_export(html)
    # Saved pages can contain relative dates; import day is not the play day.
    soup = BeautifulSoup(html, "html.parser")
    relative_ids = set()
    from urllib.parse import parse_qs, urlparse
    for row in soup.select("tr"):
        link = row.select_one('a.table_name[href*="table="]')
        cells = row.find_all("td", recursive=False)
        if not link or len(cells) < 2:
            continue
        text = cells[1].get_text(" ", strip=True).lower()
        if "today" in text or "yesterday" in text:
            relative_ids.update(parse_qs(urlparse(link.get("href", "")).query).get("table", []))
    return [{
        "source": "bga", "play_id": g["table_id"], "title": g["game_name"],
        "played": g["play_date"].date().isoformat() if g["play_date"] and g["table_id"] not in relative_ids else None,
        "player_count": len(g["players"]) or None, "abandoned": g["result"] == "abandoned",
        "thumbnail": g["game_thumbnail"],
    } for g in parsed["games"]]


def parse_workbook(content: bytes) -> list[dict]:
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        sheet = workbook["Game Records"] if "Game Records" in workbook.sheetnames else workbook.active
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows, ())
        columns = {str(v).strip().lower(): i for i, v in enumerate(headers) if v is not None}
        title_col = next((columns[k] for k in ("game title", "title", "game") if k in columns), None)
        date_col = next((columns[k] for k in ("date played", "played at", "date") if k in columns), None)
        if title_col is None or date_col is None:
            raise ValueError("The first row needs Game Title and Date Played columns.")
        plays = []
        for row_number, row in enumerate(rows, 2):
            title = row[title_col] if title_col < len(row) else None
            played = row[date_col] if date_col < len(row) else None
            if not title and not played:
                continue
            if not title or not str(title).strip():
                raise ValueError(f"Row {row_number} has no game title.")
            if isinstance(played, datetime):
                played = played.date()
            elif isinstance(played, date):
                pass
            elif isinstance(played, str):
                if played.strip():
                    try:
                        played = datetime.fromisoformat(played.strip()).date()
                    except ValueError as error:
                        raise ValueError(f"Row {row_number} needs an ISO date (YYYY-MM-DD) or an Excel date.") from error
                else:
                    played = None
            elif played is not None:
                raise ValueError(f"Row {row_number} has an invalid date.")
            table = row[columns["table id"]] if "table id" in columns and columns["table id"] < len(row) else None
            result = row[columns["result"]] if "result" in columns and columns["result"] < len(row) else None
            # Rows without an external identifier are stable for re-importing the same file.
            import hashlib
            identity = hashlib.sha256(content).hexdigest() + f":{row_number}"
            plays.append({
                "source": "bga" if table else "xlsx", "play_id": str(table) if table else identity,
                "title": str(title).strip(), "played": played.isoformat() if played else None,
                "player_count": None, "abandoned": str(result).strip().lower() == "abandoned",
                "thumbnail": None,
            })
        return plays
    finally:
        workbook.close()


def import_plays(db: sqlite3.Connection, plays: list[dict]) -> int:
    before = db.total_changes
    with db:
        db.executemany("""INSERT OR IGNORE INTO plays
            (source,play_id,title,played,player_count,abandoned,thumbnail)
            VALUES (:source,:play_id,:title,:played,:player_count,:abandoned,:thumbnail)""", plays)
    return db.total_changes - before


def import_images(db: sqlite3.Connection, content: bytes) -> int:
    images = []
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        total = 0
        for member in archive.infolist():
            filename = Path(member.filename.replace("\\", "/")).name
            if member.is_dir() or Path(filename).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                continue
            total += member.file_size
            if member.file_size > 10 * 1024 * 1024 or total > 100 * 1024 * 1024:
                raise ValueError("Artwork ZIP exceeds the 10 MB per image or 100 MB total limit.")
            images.append((filename, archive.read(member)))
    with db:
        db.executemany("INSERT OR REPLACE INTO images (filename,content) VALUES (?,?)", images)
    return len(images)


def profile(plays: list[dict], start: date | None = None, end: date | None = None) -> list[dict]:
    groups = defaultdict(list)
    for play in plays:
        if play["abandoned"]:
            continue
        played = date.fromisoformat(play["played"]) if play["played"] else None
        if (start or end) and (played is None or (start and played < start) or (end and played > end)):
            continue
        groups[play["title"]].append(played)
    if not groups:
        return []
    # For historical periods, measure recency against that period's end, not today.
    reference = end or max((d for dates in groups.values() for d in dates if d), default=date.today())
    ranked = []
    for title, dates in groups.items():
        dated = [d for d in dates if d]
        recent = max(dated) if dated else None
        months = len({(d.year, d.month) for d in dated})
        recency = 1 / (1 + max(0, (reference - recent).days) / 365) if recent else 0
        # Undated plays still contribute frequency, but make no recency or consistency claim.
        score = math.sqrt(len(dates)) * (1 + 0.35 * recency + 0.10 * math.log1p(months))
        ranked.append({"title": title, "plays": len(dates), "last_played": recent,
                       "months": months, "score": score})
    ranked.sort(key=lambda g: (-g["score"], g["title"].casefold()))
    top = ranked[:10]
    total = sum(g["score"] for g in top)
    for game in top:
        game["share"] = game["score"] / total
    return top


def traits(top: list[dict], metadata: dict, field: str) -> dict[str, list[tuple[str, float]]]:
    result = defaultdict(list)
    for game in top:
        values = metadata.get(game["title"].casefold(), {}).get(field, [])
        if values:
            for value in values:
                result[value].append((game["title"], game["share"] / len(values)))
    return dict(sorted(result.items(), key=lambda item: (-sum(x[1] for x in item[1]), item[0])))


def parse_trait_workbook(content: bytes) -> list[dict]:
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        rows = workbook.active.iter_rows(values_only=True)
        headers = next(rows, ())
        columns = {str(value).strip().casefold(): i for i, value in enumerate(headers) if value is not None}
        required = ("game title", "theme", "descriptive terms")
        if not all(name in columns for name in required):
            raise ValueError("The first row needs Game Title, Theme and Descriptive terms columns.")
        games, seen = [], set()
        for row_number, row in enumerate(rows, 2):
            values = [row[columns[name]] if columns[name] < len(row) else None for name in required]
            if all(value is None or value == "" for value in values):
                continue
            if any(value is not None and not isinstance(value, str) for value in values):
                raise ValueError(f"Row {row_number} needs text values for title, theme and descriptive terms.")
            title, theme, description = (value.strip() if value else "" for value in values)
            if not title or not (theme or description):
                raise ValueError(f"Row {row_number} needs a title and at least a theme or descriptive term.")
            if title.casefold() in seen:
                raise ValueError(f"Row {row_number} duplicates the game title {title!r}.")
            seen.add(title.casefold())
            terms = []
            for term in description.split(","):
                term = term.strip()
                if term and term.casefold() not in {item.casefold() for item in terms}:
                    terms.append(term)
            games.append({"title": title, "themes": [theme] if theme else [], "descriptors": terms})
        if not games:
            raise ValueError("The workbook contains no game descriptions.")
        return games
    finally:
        workbook.close()


def import_trait_workbook(db: sqlite3.Connection, content: bytes) -> int:
    games = parse_trait_workbook(content)
    timestamp = datetime.now(timezone.utc).isoformat()
    with db:
        db.executemany("""INSERT INTO external_metadata (title,source,source_id,data,fetched_at)
            VALUES (?,?,?,?,?) ON CONFLICT(title,source) DO UPDATE SET
            source_id=excluded.source_id, data=excluded.data, fetched_at=excluded.fetched_at""",
            [(game["title"], "Provided workbook", game["title"], json.dumps(game), timestamp) for game in games])
    return len(games)


def load_metadata(db: sqlite3.Connection, bundled_games: list[dict] | None = None) -> dict:
    records = defaultdict(dict)
    for game in bundled_games or []:
        records[game["title"].casefold()]["Bundled workbook"] = game
    for row in db.execute("SELECT title,data FROM metadata"):
        records[row["title"].casefold()]["BGG"] = json.loads(row["data"])
    for row in db.execute("SELECT title,source,data FROM external_metadata"):
        records[row["title"].casefold()][row["source"]] = json.loads(row["data"])
    result = {}
    for key, sources in records.items():
        preferred = [sources[name] for name in ("BGG", "Board Game Database", "Provided workbook", "Bundled workbook") if name in sources]
        game = {"sources": sources, "duration_estimates": {}}
        for field in ("title", "mechanics", "themes", "descriptors", "min_players", "max_players", "year"):
            game[field] = next((record[field] for record in preferred if record.get(field)), [] if field in ("mechanics", "themes", "descriptors") else None)
        for source, record in sources.items():
            if source == "BGG" and record.get("duration"):
                game["duration_estimates"][source] = {"min": None, "max": record["duration"]}
            elif source == "Board Game Database" and (record.get("duration_min") or record.get("duration_max")):
                game["duration_estimates"][source] = {"min": record.get("duration_min"), "max": record.get("duration_max")}
        duration_source = next((source for source in ("BGG", "Board Game Database")
                                if game["duration_estimates"].get(source, {}).get("max")), None)
        game["duration_source"] = duration_source
        game["duration"] = game["duration_estimates"][duration_source]["max"] if duration_source else None
        result[key] = game
    return result


def cached_bgdb_game(db: sqlite3.Connection, game_id: str, now: datetime | None = None) -> tuple[dict, str] | None:
    now = now or datetime.now(timezone.utc)
    rows = db.execute(
        "SELECT data,fetched_at FROM external_metadata WHERE source=? AND source_id=? ORDER BY fetched_at DESC",
        ("Board Game Database", game_id),
    )
    for row in rows:
        fetched = datetime.fromisoformat(row["fetched_at"])
        if timedelta(0) <= now - fetched < timedelta(days=1):
            return json.loads(row["data"]), row["fetched_at"]
    return None


def save_bgdb_game(db: sqlite3.Connection, title: str, game: dict, fetched_at: str | None = None) -> None:
    timestamp = fetched_at or datetime.now(timezone.utc).isoformat()
    with db:
        db.execute("""INSERT OR REPLACE INTO external_metadata
            (title,source,source_id,data,fetched_at) VALUES (?,?,?,?,?)""",
            (title, "Board Game Database", game["id"], json.dumps(game), timestamp))


def duration_text(game: dict) -> str:
    parts = []
    for source, estimate in game.get("duration_estimates", {}).items():
        low, high = estimate.get("min"), estimate.get("max")
        if low and high and low != high:
            value = f"{low}–{high}"
        elif high and source == "Board Game Database" and not low:
            value = f"up to {high}"
        elif high:
            value = str(high)
        else:
            value = f"at least {low}"
        parts.append(f"{source}: {value} min")
    return " · ".join(parts) or "Listed duration unknown"


def duration_summaries(top: list[dict], metadata: dict) -> dict:
    summaries = {}
    for source in ("BGG", "Board Game Database"):
        entries = [(g["share"], metadata.get(g["title"].casefold(), {}).get("duration_estimates", {}).get(source))
                   for g in top]
        lower_only = [(weight, estimate) for weight, estimate in entries
                      if estimate and estimate.get("min") and not estimate.get("max")]
        entries = [(weight, estimate) for weight, estimate in entries if estimate and estimate.get("max")]
        if not entries:
            if lower_only:
                total = sum(weight for weight, _ in lower_only)
                low = sum(weight * estimate["min"] for weight, estimate in lower_only) / total
                summaries[source] = {"min": low, "max": None, "count": len(lower_only)}
            continue
        total = sum(weight for weight, _ in entries)
        high = sum(weight * estimate["max"] for weight, estimate in entries) / total
        low = (sum(weight * estimate["min"] for weight, estimate in entries) / total
               if all(estimate.get("min") for _, estimate in entries) else None)
        summaries[source] = {"min": low, "max": high, "count": len(entries)}
    return summaries


def duration_under(game: dict, limit: int, source: str) -> bool:
    if source == "Preferred":
        source = game.get("duration_source")
    maximum = game.get("duration_estimates", {}).get(source, {}).get("max")
    return maximum is not None and maximum < limit
