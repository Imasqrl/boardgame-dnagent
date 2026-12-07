from __future__ import annotations

import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("BGG redirected the request; no credentials were forwarded.")


def _request(endpoint: str, params: dict) -> ET.Element:
    token = os.environ.get("BGG_API_TOKEN", "").strip()
    if not token:
        raise ValueError("Set BGG_API_TOKEN before requesting BGG metadata.")
    url = "https://boardgamegeek.com/xmlapi2/" + endpoint + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token, "User-Agent": "BoardgameDNAgent/0.1"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=20) as response:
            if response.status != 200:
                raise ValueError(f"BGG returned HTTP {response.status}; try again later.")
            content = response.read(5_000_001)
        if len(content) > 5_000_000:
            raise ValueError("BGG returned an unexpectedly large response.")
        return ET.fromstring(content)
    except urllib.error.HTTPError as error:
        raise ValueError(f"BGG returned HTTP {error.code}; check authorization or try again later.") from error
    except urllib.error.URLError as error:
        raise ValueError(f"Could not reach BGG: {error.reason}") from error
    except ET.ParseError as error:
        raise ValueError("BGG returned invalid XML.") from error


def search(title: str) -> list[dict]:
    root = _request("search", {"query": title, "type": "boardgame"})
    results = []
    for item in root.findall("item")[:20]:
        name = item.find("name")
        if name is not None and item.get("id"):
            year = item.find("yearpublished")
            results.append({"id": int(item.get("id")), "title": name.get("value", ""),
                            "year": year.get("value", "") if year is not None else ""})
    return results


def game_details(game_id: int) -> dict:
    root = _request("thing", {"id": game_id, "type": "boardgame"})
    item = root.find("item")
    if item is None:
        raise ValueError("BGG returned no game for this ID.")

    def number(tag):
        node = item.find(tag)
        value = node.get("value", "") if node is not None else ""
        return int(value) if value.isdigit() and int(value) > 0 else None

    names = item.findall("name")
    name = next((n.get("value") for n in names if n.get("type") == "primary"), None)
    if not name:
        raise ValueError("BGG returned a game without a primary title.")
    return {
        "id": game_id, "title": name,
        "mechanics": [n.get("value") for n in item.findall("link") if n.get("type") == "boardgamemechanic" and n.get("value")],
        "themes": [n.get("value") for n in item.findall("link") if n.get("type") == "boardgamecategory" and n.get("value")],
        "duration": number("playingtime"), "min_players": number("minplayers"),
        "max_players": number("maxplayers"), "year": number("yearpublished"),
    }
