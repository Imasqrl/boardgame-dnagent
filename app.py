from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path

import streamlit as st

import bgdb
import bgg
from art import game_cover, helix, profile_art
from core import (ROOT, cached_bgdb_game, connect, duration_summaries, duration_text, duration_under,
                  import_images, import_plays, import_trait_workbook, load_metadata, parse_bga,
                  parse_trait_workbook, parse_workbook, profile, save_bgdb_game, traits)

st.set_page_config(page_title="Boardgame DNAgent", page_icon=":material/genetics:", layout="wide")
hosted = st.session_state.get("_dnagent_hosted_mode", False)
if hosted:
    if "_dnagent_tempdir" not in st.session_state:
        st.session_state["_dnagent_tempdir"] = tempfile.TemporaryDirectory(prefix="dnagent-")
    db_path = Path(st.session_state["_dnagent_tempdir"].name) / "profile.db"
else:
    db_path = Path(os.environ.get("DNAGENT_DATABASE", ROOT / "dnagent.db"))
db = connect(db_path)


@st.cache_data(ttl=300, max_entries=100, show_spinner=False)
def search_bgdb(title: str) -> list[dict]:
    return bgdb.search(title)


@st.cache_data(max_entries=2, show_spinner=False)
def bundled_workbook(content: bytes) -> list[dict]:
    return parse_trait_workbook(content)


def navigate(target: str) -> None:
    st.session_state["navigation"] = target


def date_controls(plays: list[dict]) -> tuple[date | None, date | None]:
    st.subheader("Date range of games played", anchor=False)
    period = st.radio(
        "Date range", ["All time", "Custom range"], horizontal=True,
        key="date_period", label_visibility="collapsed", persist_state="session",
    )
    if period == "All time":
        return None, None
    dates = [date.fromisoformat(p["played"]) for p in plays if p["played"]]
    st.session_state.setdefault("dna_start", min(dates, default=date.today()))
    st.session_state.setdefault("dna_end", max(dates, default=date.today()))
    start = st.date_input("From", key="dna_start", persist_state="session")
    end = st.date_input("To", key="dna_end", persist_state="session")
    if start > end:
        st.error("The start date must be on or before the end date.")
    st.caption("Undated plays are excluded from a date-filtered view.")
    return start, end


_, sign, _ = st.columns([1, 4, 1])
with sign:
    st.image(str(ROOT / "assets" / "cafe-sign.png"), alt="Boardgame DNAgent: Discover your gaming genome", width="stretch")
st.session_state.setdefault("navigation", "Home & import")
page = st.segmented_control(
    "Explore the game café",
    ["Home & import", "My gaming DNA", "Explore strands", "Find your next table", "Game Oracle", "Game metadata"],
    key="navigation", required=True, wrap=True,
    label_visibility="collapsed", width="stretch",
)

if page == "Home & import":
    left, middle, right = st.columns([1.25, 1.05, 0.7])
    with left:
        with st.container(border=True):
            st.header("Examine your gaming DNA")
            st.write("Import your game play history and uncover the unique patterns in your tabletop tastes.")
            st.subheader("Import game history", anchor=False)
            upload = st.file_uploader("BGA history HTML or play-history Excel", type=["html", "htm", "xlsx"])
            images = st.file_uploader("Optional BGA cached artwork ZIP", type=["zip"])
            if st.button("Import game history", disabled=upload is None, icon=":material/upload:"):
                try:
                    plays = parse_workbook(upload.getvalue()) if upload.name.lower().endswith(".xlsx") else parse_bga(upload.getvalue())
                    if not plays:
                        raise ValueError("No recognizable game-history rows were found.")
                    image_count = import_images(db, images.getvalue()) if images else 0
                    added = import_plays(db, plays)
                    st.success(f"Imported {added} new tables; {len(plays) - added} already existed. Saved {image_count} artwork files.")
                except (ValueError, OSError, zipfile.BadZipFile) as error:
                    st.error(f"Import failed: {error}")
            st.caption("Excel: one play per row, with Game Title and Date Played columns. Blank dates are allowed.")
            with st.expander("Add a play by hand"):
                with st.form("manual_play"):
                    title = st.text_input("Game title")
                    played = st.date_input("Date played", value=date.today())
                    submitted = st.form_submit_button("Add play")
                if submitted:
                    if not title.strip():
                        st.error("Enter a game title.")
                    else:
                        from uuid import uuid4
                        import_plays(db, [{"source": "manual", "play_id": str(uuid4()), "title": title.strip(),
                                           "played": played.isoformat(), "player_count": None,
                                           "abandoned": False, "thumbnail": None}])
                        st.success("Play saved.")
            landing_plays = [dict(row) for row in db.execute("SELECT * FROM plays")]
            landing_start, landing_end = date_controls(landing_plays)
            invalid_range = landing_start and landing_end and landing_start > landing_end
            landing_top = [] if invalid_range else profile(landing_plays, landing_start, landing_end)
            st.button("Analyze my gaming DNA", type="primary", icon=":material/genetics:",
                      disabled=not landing_top, width="stretch", on_click=navigate, args=("My gaming DNA",))
            st.caption("Abandoned tables stay in history but do not shape your DNA.")
    with middle:
        with st.container(border=True):
            st.subheader("Explore your strands", anchor=False)
            st.write("Discover which top games contributed to your mechanics and themes.")
            st.button("Explore strands", icon=":material/genetics:", width="stretch",
                      on_click=navigate, args=("Explore strands",))
        with st.container(border=True):
            st.subheader("Find your next table", anchor=False)
            st.write("Rediscover hidden gems and find games with traits you enjoy.")
            st.button("Find games", icon=":material/table_restaurant:", width="stretch",
                      on_click=navigate, args=("Find your next table",))
        with st.container(border=True):
            st.subheader("Ask the Game Oracle", anchor=False)
            st.write("Turn your ideal game night into an editable set of filters.")
            st.button("Ask the oracle", icon=":material/search:", width="stretch",
                      on_click=navigate, args=("Game Oracle",))
    with right:
        st.subheader("Your gaming helix", anchor=False)
        st.image(helix(landing_top, db), alt="Gaming DNA helix with your influential games" if landing_top else "Decorative gaming DNA helix", width="stretch")
        st.caption("Your top games appear here after import." if not landing_top else "Your most influential games, in the selected date range.")
    if hosted:
        st.info("Your uploaded history and metadata are stored temporarily on the hosting server for this browser session. They are lost when the session ends or the app restarts; keep your original files for reimport.")
    else:
        st.caption("Your history stays local. Choose a metadata source and match games when you wish; no AI service is used.")
    st.caption("XML import, rulebook grounding and share cards are not available yet.")

all_plays = [dict(row) for row in db.execute("SELECT * FROM plays")]
bundled_games = bundled_workbook((ROOT / "assets" / "BGG-GameTitles-Themed.xlsx").read_bytes())
metadata = load_metadata(db, bundled_games)

if page in {"My gaming DNA", "Explore strands", "Find your next table", "Game Oracle"}:
    with st.sidebar:
        start, end = date_controls(all_plays)
    top = [] if start and end and start > end else profile(all_plays, start, end)

if page in {"My gaming DNA", "Explore strands", "Find your next table", "Game Oracle"} and not top:
    st.info("Import a play history or choose a range with completed games to discover your DNA.")
elif page == "My gaming DNA":
    mechanics = traits(top, metadata, "mechanics")
    themes = traits(top, metadata, "themes")
    descriptors = traits(top, metadata, "descriptors")
    first_mechanic = next(iter(mechanics), None)
    first_theme = next(iter(themes), None)
    title = (f"The {first_mechanic} Explorer" if first_mechanic else
             f"The {first_theme.title()} Explorer" if first_theme else f"The {top[0]['title']} Explorer")
    available = [(g, metadata.get(g["title"].casefold(), {})) for g in top]
    durations = duration_summaries(top, metadata)
    years = [m["year"] for _, m in available if m.get("year")]
    top_titles = {g["title"].casefold() for g in top}
    player_counts = Counter(p["player_count"] for p in all_plays if p["title"].casefold() in top_titles and not p["abandoned"] and p["player_count"] and
                            (not start or (p["played"] and date.fromisoformat(p["played"]) >= start)) and
                            (not end or (p["played"] and date.fromisoformat(p["played"]) <= end)))
    portrait, introduction, summary = st.columns([1.1, 1.2, 1])
    with portrait:
        st.image(profile_art(top, db), alt="Collage of artwork from your most influential games", width="stretch")
        st.caption("Your top games, pictured from locally available artwork. Missing covers appear as initials.")
    with introduction:
        st.caption("YOUR GAMING PROFILE")
        st.header(title)
        if first_mechanic or first_theme:
            st.write("Your top games suggest an affinity for " + " and ".join(x for x in [first_mechanic, first_theme] if x) + ".")
        else:
            st.write("Your gaming identity is taking shape from your play history. Match game metadata to reveal its mechanics and themes.")
        if descriptors:
            st.write("The theme workbook describes these games with terms such as " + ", ".join(list(descriptors)[:3]) + ".")
        st.write(f"Your leading DNA element is **{top[0]['title']}**, with {top[0]['plays']} recorded plays in this view.")
        st.caption("A history reflects what you played, not necessarily every game you liked.")
    with summary:
        with st.container(border=True):
            st.subheader("Your genome at a glance", anchor=False)
            st.write("**Top mechanics:** " + (", ".join(list(mechanics)[:3]) if mechanics else "Not yet available"))
            st.write("**Top themes:** " + (", ".join(list(themes)[:3]) if themes else "Not yet available"))
            if descriptors:
                st.write("**Top descriptive terms:** " + ", ".join(list(descriptors)[:3]))
                st.caption("Descriptive terms from the bundled or uploaded workbook can include mechanics, styles and components.")
            if durations:
                st.write("**Listed durations (weighted averages):**")
                for source, estimate in durations.items():
                    if source == "BGG":
                        value = f"{estimate['max']:.0f} min listed time"
                    elif estimate["max"] is None:
                        value = f"{estimate['min']:.0f} min lower estimate"
                    elif estimate["min"] is not None:
                        value = f"{estimate['min']:.0f}–{estimate['max']:.0f} min range"
                    else:
                        value = f"{estimate['max']:.0f} min upper estimate"
                    st.caption(f"{source}: {value} · {estimate['count']} of {len(top)} top games")
            else:
                st.write("**Typical listed duration:** unknown")
            st.write(f"**Most common recorded table size:** {player_counts.most_common(1)[0][0]} players" if player_counts else "**Recorded table size:** unknown")
            st.write(f"**Release years:** {min(years)}–{max(years)}" if years else "**Release years:** unknown")
    left, middle, right = st.columns([1.1, 1.2, 0.7])
    with left:
        with st.container(border=True):
            st.subheader("Top 10 DNA elements", anchor=False)
            st.caption("Influence blends frequency, recency and consistency.")
            for i, game in enumerate(top, 1):
                image_column, detail_column = st.columns([1, 4], vertical_alignment="center")
                with image_column:
                    cover = game_cover(game["title"], db)
                    if cover:
                        st.image(cover, alt=f"{game['title']} game artwork", width="stretch")
                    else:
                        st.markdown(f"**#{i}**")
                with detail_column:
                    st.markdown(f"**{i}. {game['title']}** · {game['share']:.1%}")
                    st.progress(game["share"], text=f"{game['plays']} plays · {game['months']} active months")
    with middle:
        with st.container(border=True):
            st.subheader("Your strands: trait composition", anchor=False)
            coverage = sum(g["title"].casefold() in metadata for g in top)
            st.caption(f"Metadata: {coverage} of {len(top)} top games matched. Each game's influence is divided among its listed traits.")
            for label, strand in (("Mechanics", mechanics), ("Themes", themes), ("Descriptive terms", descriptors)):
                st.markdown(f"**{label}**")
                if not strand:
                    st.caption("Add game metadata to reveal these strands.")
                for name, contributions in list(strand.items())[:5]:
                    share = sum(value for _, value in contributions)
                    st.progress(min(share, 1.0), text=f"{name} · {share:.1%}")
            st.button("Explore your strands", icon=":material/genetics:", width="stretch",
                      on_click=navigate, args=("Explore strands",))
    with right:
        st.subheader("Your gaming helix", anchor=False)
        st.image(helix(top, db), alt="DNA helix with artwork from your top games", width="stretch")
        st.caption("Missing artwork is shown as initials.")

elif page == "Explore strands":
    st.header("Explore your strands")
    fields = {"Mechanics": "mechanics", "Themes": "themes", "Descriptive terms": "descriptors"}
    default = next((i for i, key in enumerate(fields.values()) if traits(top, metadata, key)), 0)
    field = st.radio("Trait", list(fields), index=default, horizontal=True)
    strands = traits(top, metadata, fields[field])
    if field == "Descriptive terms":
        st.caption("Terms from the bundled or uploaded workbook may describe mechanics, styles, themes or components.")
    if not strands:
        st.info("Match your top games to a metadata source to explore these strands.")
    else:
        selected = st.selectbox("Choose a strand", list(strands))
        contributions = strands[selected]
        st.subheader(selected)
        st.caption(f"{sum(v for _, v in contributions):.1%} of the top-10 influence, divided across each game's listed {field.lower()}.")
        for title, value in contributions:
            st.progress(min(value, 1.0), text=f"{title} · {value:.1%}")

elif page == "Find your next table":
    st.header("Find your next table")
    st.caption("Suggestions use the bundled and locally matched metadata catalog. Match more games to widen it.")
    reference = set(traits(top, metadata, "mechanics")) | set(traits(top, metadata, "themes"))
    played_titles = {p["title"].casefold() for p in all_plays if not p["abandoned"]}
    top_titles = {g["title"].casefold() for g in top}
    candidates = []
    for key, game in metadata.items():
        if key in top_titles:
            continue
        overlap = reference.intersection(game.get("mechanics", []) + game.get("themes", []))
        if overlap:
            candidates.append((len(overlap), game, key in played_titles, sorted(overlap), key))
    candidates.sort(key=lambda c: (-c[0], c[1]["title"].casefold()))
    kind = st.radio("Shelf", ["Rediscoveries", "New discoveries"], horizontal=True)
    filtered = [c for c in candidates if c[2] == (kind == "Rediscoveries")]
    if not filtered:
        st.info("No matches yet. Add metadata for your top games and more catalog titles.")
    for _, game, _, reasons, key in filtered[:10]:
        with st.container(border=True):
            st.subheader(game["title"])
            st.write("Why it fits: " + ", ".join(reasons[:5]))
            st.caption(duration_text(game))
            if kind == "Rediscoveries":
                last = max((p["played"] for p in all_plays if p["title"].casefold() == key and p["played"] and not p["abandoned"]), default=None)
                st.caption(f"Last recorded play: {last}" if last else "Previously played; date unknown.")

elif page == "Game Oracle":
    st.header("Ask the Game Oracle")
    st.caption("A local, rule-based prototype: search the bundled and locally matched catalog. It recognizes player counts, 'under N minutes' and known 'like X' titles; select other traits manually.")
    question = st.text_input("What are you looking for?", placeholder="A game for 4 players under 45 minutes")
    if st.button("Make editable filters"):
        cap = re.search(r"\b(\d+)\s+or\s+fewer\s+(?:players?|people)\b", question, re.I)
        players = re.search(r"\b(?:for\s+)?(\d+)\s*(?:players?|people)\b", question, re.I)
        duration = re.search(r"\b(?:under|less than)\s+(\d+)\s*(?:minutes?|mins?)\b", question, re.I)
        like = re.search(r"\blike\s+(.+?)(?:\s+(?:for|under|with)\b|$)", question, re.I)
        name = like.group(1).strip().casefold() if like else ""
        similar = next((key for key, game in metadata.items() if name and
                        (key == name or game["title"].casefold() == name)), None)
        values = [int(players.group(1)) if players else 0, int(cap.group(1)) if cap else 0,
                  int(duration.group(1)) if duration else 0]
        if values[0] > 50 or values[1] > 50 or values[2] > 1000:
            st.error("This prototype supports up to 50 players and 1,000 minutes in its filters.")
        else:
            st.session_state.oracle_players, st.session_state.oracle_max_players, st.session_state.oracle_duration = values
            st.session_state.oracle_similar = similar or ""
            st.session_state.oracle_warn = (
                "The 'like' title is not in your matched catalog. Add it in Game metadata first."
                if like and not similar else
                "No supported filters found. Set the filters below; other wording is not interpreted yet."
                if question and not (players or cap or duration or similar) else ""
            )
    if st.session_state.get("oracle_warn"):
        st.warning(st.session_state.oracle_warn)
    with st.form("oracle"):
        player_filter = st.number_input("Supports this many players (0 = any)", min_value=0, max_value=50, key="oracle_players")
        max_players = st.number_input("Maximum supported players (0 = any)", min_value=0, max_value=50, key="oracle_max_players")
        duration_filter = st.number_input("Under this many minutes (0 = any)", min_value=0, max_value=1000, key="oracle_duration")
        duration_source = st.selectbox("Duration source", ["Preferred", "BGG", "Board Game Database"],
                                       help="Preferred uses BGG's listed time when available, otherwise the Board Game Database's upper estimate.")
        st.caption("Under means strictly less than the selected source's listed time (BGG) or upper estimate (Board Game Database). Missing upper estimates are excluded.")
        similar = st.selectbox("Like a game", [""] + sorted(metadata), format_func=lambda key: metadata[key]["title"] if key else "Any game", key="oracle_similar")
        choices = sorted({x for game in metadata.values() for x in game.get("mechanics", []) + game.get("themes", [])})
        tags = st.multiselect("Mechanics or themes", choices)
        run = st.form_submit_button("Find games")
    if run:
        results = []
        reference = set(metadata[similar].get("mechanics", []) + metadata[similar].get("themes", [])) if similar else set()
        for key, game in metadata.items():
            if key == similar:
                continue
            if player_filter and not (game.get("min_players") and game.get("max_players") and game["min_players"] <= player_filter <= game["max_players"]):
                continue
            if max_players and not (game.get("max_players") and game["max_players"] <= max_players):
                continue
            if duration_filter and not duration_under(game, duration_filter, duration_source):
                continue
            if not set(tags).issubset(game.get("mechanics", []) + game.get("themes", [])):
                continue
            overlap = reference.intersection(game.get("mechanics", []) + game.get("themes", []))
            if similar and not overlap:
                continue
            results.append((game, sorted(overlap)))
        if not results:
            st.info("No catalog games match. Unknown values are excluded from strict filters.")
        for game, overlap in sorted(results, key=lambda item: (-len(item[1]), item[0]["title"].casefold())):
            st.markdown(f"**{game['title']}** — {duration_text(game)} · {game.get('min_players') or '?'}–{game.get('max_players') or '?'} players")
            if overlap:
                st.caption("Shared traits: " + ", ".join(overlap[:5]))

elif page == "Game metadata":
    st.header("Connect the game dots")
    st.caption("The supplied theme workbook is included by default. Import another workbook to add or override its descriptions.")
    with st.expander("Import a local theme workbook"):
        theme_file = st.file_uploader("Workbook with Game Title, Theme and Descriptive terms", type=["xlsx"])
        if st.button("Import theme workbook", disabled=theme_file is None):
            try:
                count = import_trait_workbook(db, theme_file.getvalue())
                metadata = load_metadata(db, bundled_games)
                st.success(f"Saved descriptions for {count} games locally. Titles match your history exactly, ignoring case.")
            except (ValueError, OSError, zipfile.BadZipFile) as error:
                st.error(f"Workbook import failed: {error}")
        st.caption(("Stored temporarily on the hosting server for this session. " if hosted else "This stays local. ") +
                   "Descriptive terms are displayed separately from verified mechanics.")
    st.write("Choose a source, search for one game, and explicitly confirm the match. Only your search title and selected game ID are sent to the chosen provider. " +
             ("Your history remains on the hosting server for this session." if hosted else "Your play history stays local."))
    provider = st.segmented_control("Metadata source", ["Board Game Database", "BGG"])
    st.caption("Board Game Database needs no key and is for noncommercial use; its free limits include 250 requests and 50 game-detail reads per week per address. [Terms](https://theboardgamedb.com/api-terms).")
    st.caption("BGG is reserved for your authorized token: set BGG_API_TOKEN in the environment before starting the app. No requests are automatic.")
    titles = {p["title"] for p in all_plays}
    titles.update(row["title"] for row in db.execute("SELECT title FROM metadata UNION SELECT title FROM external_metadata"))
    top_titles = [game["title"] for game in profile(all_plays)]
    options = top_titles + sorted(titles.difference(top_titles), key=str.casefold)
    choice = st.selectbox("Match an imported or saved game, or add a new discovery", ["Add a different game"] + options,
                          help="Your all-time top games are listed first.")
    query = st.text_input("Game to search", value="" if choice == "Add a different game" else choice)
    if choice != "Add a different game" and choice.casefold() in metadata:
        matched = metadata[choice.casefold()]["sources"]
        st.caption("Saved sources: " + " · ".join(f"{source}: {item['title']}" for source, item in matched.items()))
    if st.button("Search selected source", disabled=not provider or not query.strip()):
        st.session_state.metadata_results = []
        try:
            st.session_state.metadata_results = search_bgdb(query.strip()) if provider == "Board Game Database" else bgg.search(query.strip())
            st.session_state.metadata_search = (provider, choice, query.strip())
            if not st.session_state.metadata_results:
                st.warning("No games found.")
        except ValueError as error:
            st.error(str(error))
    results = st.session_state.get("metadata_results", [])
    if results:
        if st.session_state.get("metadata_search") != (provider, choice, query.strip()):
            st.warning("Your selection changed; search again before saving a match.")
        else:
            def result_label(i):
                result = results[i]
                extra = f" · {result['kind']}" if result.get("kind") else ""
                if result.get("approximate"):
                    extra += " · approximate match"
                if result.get("matched_name"):
                    extra += f" · matched as {result['matched_name']}"
                return f"{result['title']} ({result.get('year') or 'year unknown'}){extra} · {result['id']}"

            selected = st.selectbox("Confirm the correct game", range(len(results)), index=None,
                                    placeholder="Choose a match", format_func=result_label)
            if st.button("Save this match", disabled=selected is None):
                try:
                    if provider == "Board Game Database":
                        cached = cached_bgdb_game(db, results[selected]["id"])
                        game = cached[0] if cached else bgdb.game_details(results[selected]["id"])
                    else:
                        cached = None
                        game = bgg.game_details(results[selected]["id"])
                    alias = game["title"] if choice == "Add a different game" else choice
                    if provider == "Board Game Database":
                        save_bgdb_game(db, alias, game, cached[1] if cached else None)
                    else:
                        with db:
                            db.execute("INSERT OR REPLACE INTO metadata (title,bgg_id,data) VALUES (?,?,?)", (alias, game["id"], json.dumps(game)))
                    st.success(f"Saved {game['title']} for {alias} from {provider}." + (" Reused the recent local cache." if cached else ""))
                    st.session_state.metadata_results = []
                    metadata = load_metadata(db, bundled_games)
                except ValueError as error:
                    st.error(str(error))
    if metadata:
        st.caption(f"{len(metadata)} catalog games available, including bundled and saved entries.")

if any("Board Game Database" in game["sources"] for game in metadata.values()) or (
    page == "Game metadata" and st.session_state.get("metadata_search", (None,))[0] == "Board Game Database"
    and st.session_state.get("metadata_results")
):
    st.caption("Data from [theboardgamedb.com](https://theboardgamedb.com) · CC BY-NC 4.0, noncommercial use.")
if metadata:
    st.caption("For shared fields, BGG is preferred, followed by Board Game Database, uploaded workbooks and the bundled workbook. Play-time estimates remain separate.")

db.close()
