from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup


def _text(node) -> str:
    return " ".join(node.stripped_strings) if node else ""


def _query_value(url: str, key: str) -> str | None:
    return parse_qs(urlparse(url).query).get(key, [None])[0]


def _date(value: str) -> datetime | None:
    for pattern in ("%m/%d/%Y at %H:%M", "%m/%d/%Y"):
        try:
            return datetime.strptime(value.strip(), pattern)
        except ValueError:
            pass
    return None


def _placement(value: str) -> tuple[int | None, str | None]:
    match = re.search(r"(\d+)(?:st|nd|rd|th)", value, re.I)
    if match:
        return int(match[1]), value.strip()
    return None, value.strip() or None


def parse_export(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    profile_match = re.search(r"gamestats\?player=(\d+)", html)
    profile_id = profile_match[1] if profile_match else None
    if not profile_id:
        profile_link = soup.select_one('a[href*="/player?id="]')
        profile_id = _query_value(profile_link.get("href", ""), "id") if profile_link else "me"
    games = []
    seen = set()
    for row in soup.select("tr"):
        game_link = row.select_one('a.table_name[href*="table="]')
        table_id = _query_value(game_link.get("href", ""), "table") if game_link else None
        cells = row.find_all("td", recursive=False)
        if not table_id or table_id in seen or len(cells) < 3:
            continue
        seen.add(table_id)
        game_image = row.select_one("img.game_icon")
        thumbnail = Path(game_image.get("src", "").replace("\\", "/")).name if game_image else None
        players = []
        for entry in row.select(".simple-score-entry"):
            link = entry.select_one('a[href*="/player?id="]')
            player_id = _query_value(link.get("href", ""), "id") if link else None
            if not player_id:
                continue
            place, label = _placement(_text(entry.select_one(".rank")))
            players.append({"player_id": player_id, "placement": place, "placement_label": label})
        own = next((player for player in players if player["player_id"] == profile_id), None)
        if not own:
            continue
        dates = cells[1].select(".smalltext")
        played = _date(_text(dates[0]) if dates else _text(cells[1]))
        notes = [_text(node) for node in cells[3].select(".smalltext")] if len(cells) > 3 else []
        ordinal = bool(own["placement_label"] and re.match(r"\d+(?:st|nd|rd|th)", own["placement_label"], re.I))
        tied_first = ordinal and own["placement"] == 1 and any(
            item["placement"] == 1 for item in players if item is not own
        )
        if any("table abandoned" in note.lower() for note in notes):
            result = "abandoned"
        elif own["placement_label"] == "Winner":
            result = "win"
        elif own["placement_label"] == "Loser":
            result = "loss"
        elif own["placement"] is None:
            result = "unknown"
        else:
            result = "draw" if tied_first else "win" if own["placement"] == 1 else "loss"
        games.append({"table_id": table_id, "game_name": _text(game_link), "game_thumbnail": thumbnail,
                      "play_date": played, "result": result, "players": players})
    return {"games": games}
