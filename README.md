# Boardgame DNAgent prototype

A Streamlit prototype inspired by the game-café concept. The BGA history parser is adapted from Board Game Navigator; the app can also use its optional local artwork library without modifying the Navigator database.

## Run

From this directory, with Python 3.12 or newer:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Import a BGA saved history HTML file, optionally with a ZIP containing its cached images. Excel imports accept one play per row with `Game Title` and `Date Played` headers (also `Game`, `Title`, `Played At`, or `Date`), dates formatted as Excel dates or ISO `YYYY-MM-DD`. Board Game Navigator's `Game Records` worksheet is supported. Empty dates remain undated. The app keeps its own `dnagent.db` locally; set `DNAGENT_DATABASE` to override its location. Do not mix different players' histories in the same database.

## Deploy on Streamlit Community Cloud

1. Connect your GitHub account at [share.streamlit.io](https://share.streamlit.io), choose this repository and its `main` branch, and set the main file to **`streamlit_app.py`**. Select Python 3.12 or newer in advanced settings.
2. Deploy and check the app's [sharing settings](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app). A private-repository app is initially private; review access before inviting anyone or making it public.
3. Import your own history in the app. The supplied theme workbook is bundled and loaded automatically; an additional workbook can be imported to add or override descriptions. Neither your local database nor your other uploads are included in this repository. Optional game artwork must also be supplied separately.

The bundled workbook and its game titles and descriptions are public in this repository. The hosted entry point keeps each browser session's history, imported metadata and uploaded images in a separate temporary database **on the hosting server**. Data is lost when the session ends or the server restarts; keep original files to reimport. It is not durable storage or a backup. Check the deployed app's own sharing settings separately from repository visibility.

When you receive a BGG token, add `BGG_API_TOKEN = "your-token"` to the app's [Community Cloud secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management), not to the repository. No token is needed for the opt-in Board Game Database.

BGA tables are deduplicated by table ID. Excel rows with a `Table ID` deduplicate against BGA tables; otherwise rows are deduplicated only on re-import of the identical workbook, not across different files. Abandoned tables remain stored but are excluded from DNA and suggestions. Relative dates in saved BGA pages are treated as unknown, rather than mistaken for the import date.

## Metadata and privacy

In **Game metadata**, opt in to The Board Game Database or BGG, search for a game, and explicitly select and save the correct match. Nothing is sent automatically: only the searched title and the selected game's ID go to the chosen provider. Matches and provider IDs are stored separately by source (locally in local mode, or temporarily per session in hosted mode). Reopening the app or navigating never refreshes them. Board Game Database search results are cached for five minutes and a game is reused for at least 24 hours before another explicitly requested detail read; after that, search and save it again to refresh it. Hosted sessions may end before that time.

The bundled workbook supplies default themes and descriptive terms automatically. You can also import a `.xlsx` theme workbook in **Game metadata**. Its first row must contain `Game Title`, `Theme`, and `Descriptive terms`; terms are comma-separated. Titles match the play history exactly, ignoring case. Reimporting updates the listed titles without removing others. For each nonempty field, metadata precedence is BGG, Board Game Database, uploaded workbook, then bundled workbook. Descriptive terms remain a separate strand: they can include mechanics, styles, or components and are not represented as verified mechanics. Workbooks do not provide durations or release years.

The Board Game Database requires no API key for personal, noncommercial use. Its data is licensed CC BY-NC 4.0: **Data from [theboardgamedb.com](https://theboardgamedb.com)**. See its [API terms](https://theboardgamedb.com/api-terms) and [limits](https://docs.theboardgamedb.com/guides/limits-and-caching/). Without an account the published limits include 250 requests and 50 game-detail reads per week per address. The app does not download its covers or crawl its catalog. Rate-limit errors are displayed instead of retried automatically.

BGG remains available for later: obtain an authorized BGG XML API application token and set `$env:BGG_API_TOKEN` before starting the app. Existing BGG matches remain intact. When both sources supply a field, BGG is preferred; Board Game Database fills missing fields. Duration estimates remain separate: profile averages are calculated per provider, never mixed. The Oracle lets you select a duration source; its default uses BGG's listed time if available, otherwise the Board Game Database's listed upper end. “Under” is strictly less than that value, and missing upper ends are excluded. These estimates are not observed BGA play durations.

No AI model or remote inference is used.

The café sign uses the supplied sign artwork, and the background detail comes from the supplied concept art. The profile collage and helix use the selected period's top games and locally available Navigator artwork or optional uploaded BGA image files, falling back to initials. The collage is not an AI-generated character. Confirm rights before distributing images. The influence score is `sqrt(plays) * (1 + 0.35 * recency + 0.10 * log1p(active months))`, with recency `1 / (1 + age in days / 365)`. Recency is measured from the selected period's end, or the latest dated play in the selected history; undated plays add frequency only. Contributions are normalized across the top 10. Strands divide each game's contribution evenly across its listed tags.

Recommendations and Oracle filters use the bundled and locally matched catalog; add other games in **Game metadata** to discover them. Strict filters exclude unknown metadata. In this prototype, the Oracle recognizes player counts, `N or fewer players` as a maximum supported player count, `under N minutes`, and `like X` for catalog games. Other traits must be selected manually.

XML import, rulebook MCP grounding, local model integration, share cards, profile character illustrations, and broader discovery are not implemented yet.
