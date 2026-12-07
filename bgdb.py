from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from uuid import UUID


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("The Board Game Database redirected the request; it was not followed.")


def _request(path: str, params: dict | None = None) -> dict:
    url = "https://api.theboardgamedb.com/v1/" + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "BoardgameDNAgent/0.1"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=20) as response:
            if response.status != 200:
                raise ValueError(f"The Board Game Database returned HTTP {response.status}.")
            raw = response.read(5_000_001)
        if len(raw) > 5_000_000:
            raise ValueError("The Board Game Database returned an unexpectedly large response.")
        data = json.loads(raw)
        if not isinstance(data, dict) or "data" not in data:
            raise ValueError("The Board Game Database returned an invalid response.")
        return data
    except urllib.error.HTTPError as error:
        if error.code == 429:
            wait = error.headers.get("Retry-After")
            detail = (f" Retry after {wait} seconds." if wait and wait.isdigit()
                      else f" Retry-After: {wait}." if wait else " Try again later.")
            raise ValueError("The Board Game Database rate limit was reached." + detail) from error
        raise ValueError(f"The Board Game Database returned HTTP {error.code}.") from error
    except urllib.error.URLError as error:
        raise ValueError(f"Could not reach the Board Game Database: {error.reason}") from error
    except OSError as error:
        raise ValueError(f"Could not reach the Board Game Database: {error}") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("The Board Game Database returned invalid JSON.") from error


def search(title: str) -> list[dict]:
    result = _request("search", {"q": title, "limit": 20})["data"]
    if not isinstance(result, list):
        raise ValueError("The Board Game Database returned invalid search results.")
    games = []
    for item in result:
        if not isinstance(item, dict) or not item.get("id") or not item.get("name"):
            raise ValueError("The Board Game Database returned a search result without an ID or title.")
        try:
            identifier = str(UUID(item["id"]))
        except (ValueError, TypeError, AttributeError) as error:
            raise ValueError("The Board Game Database returned an invalid game ID.") from error
        games.append({
            "id": identifier, "title": item["name"], "year": item.get("yearPublished"),
            "kind": item.get("kind"), "approximate": item.get("approximate") is True,
            "matched_name": item.get("matchedName"),
        })
    return games


def game_details(game_id: str) -> dict:
    try:
        identifier = str(UUID(game_id))
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("Invalid Board Game Database game ID.") from error
    item = _request("games/" + identifier)["data"]
    if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
        raise ValueError("The Board Game Database returned a game without a title.")
    try:
        returned_id = str(UUID(item["id"]))
    except (KeyError, ValueError, TypeError, AttributeError) as error:
        raise ValueError("The Board Game Database returned an invalid game ID.") from error
    if returned_id != identifier:
        raise ValueError("The Board Game Database returned a different game ID than requested.")

    def positive(value):
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None

    def names(group, field):
        values = group.get(field, [])
        if not isinstance(values, list) or any(not isinstance(value, dict) or not isinstance(value.get("name"), str) for value in values):
            raise ValueError(f"The Board Game Database returned invalid {field}.")
        return [value["name"] for value in values if value["name"]]

    players = item.get("players") or {}
    playtime = item.get("playtime") or {}
    credits = item.get("credits") or {}
    if not all(isinstance(value, dict) for value in (players, playtime, credits)):
        raise ValueError("The Board Game Database returned invalid game details.")
    minimum, maximum = positive(playtime.get("min")), positive(playtime.get("max"))
    if minimum and maximum and minimum > maximum:
        raise ValueError("The Board Game Database returned an invalid play-time range.")
    return {
        "id": returned_id, "title": item["name"], "mechanics": names(credits, "mechanics"),
        "themes": names(credits, "categories"), "duration_min": minimum, "duration_max": maximum,
        "min_players": positive(players.get("min")), "max_players": positive(players.get("max")),
        "year": positive(item.get("yearPublished")),
    }
