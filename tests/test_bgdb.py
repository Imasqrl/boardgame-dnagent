import io
import json
import sys
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bgdb
from core import cached_bgdb_game, connect, duration_summaries, duration_text, duration_under, load_metadata, save_bgdb_game


GAME_ID = "4385bb8a-6ce6-44fc-9880-160baab157b1"


class BoardGameDatabaseTests(unittest.TestCase):
    def test_search_and_details_keep_uuid_range_and_traits(self):
        response = {"data": [{"id": GAME_ID, "name": "Azul", "yearPublished": 2017,
                              "matchedName": "Azul", "approximate": True, "kind": "game"}]}
        with patch.object(bgdb, "_request", return_value=response):
            match = bgdb.search("Azul")[0]
        self.assertEqual(match["id"], GAME_ID)
        self.assertTrue(match["approximate"])
        detail = {"data": {"id": GAME_ID, "name": "Azul", "yearPublished": 2017,
                           "players": {"min": 2, "max": 4}, "playtime": {"min": 30, "max": 45},
                           "credits": {"mechanics": [{"name": "Drafting"}], "categories": [{"name": "Abstract"}]}}}
        with patch.object(bgdb, "_request", return_value=detail):
            game = bgdb.game_details(GAME_ID)
        self.assertEqual((game["duration_min"], game["duration_max"]), (30, 45))
        self.assertEqual(game["mechanics"], ["Drafting"])
        self.assertEqual(game["themes"], ["Abstract"])
        self.assertNotIn("image", game)

    def test_rate_limit_reports_retry_after(self):
        error = urllib.error.HTTPError("https://example.invalid", 429, "rate limited",
                                       {"Retry-After": "3600"}, io.BytesIO())
        with patch("bgdb.urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = error
            with self.assertRaisesRegex(ValueError, "Retry after 3600 seconds"):
                bgdb.search("Azul")
            opener.return_value.open.assert_called_once()

    def test_cache_preserves_legacy_bgg_and_filters_by_source(self):
        db = connect(":memory:")
        legacy = {"id": 13, "title": "Azul", "duration": 40, "mechanics": ["BGG mechanic"],
                  "themes": [], "min_players": 2, "max_players": 4, "year": 2017}
        db.execute("INSERT INTO metadata VALUES (?,?,?)", ("Azul", 13, json.dumps(legacy)))
        now = datetime.now(timezone.utc)
        alternative = {"id": GAME_ID, "title": "Azul", "duration_min": 30, "duration_max": 45,
                       "mechanics": ["Other mechanic"], "themes": ["Abstract"],
                       "min_players": 2, "max_players": 4, "year": 2017}
        save_bgdb_game(db, "Azul", alternative, now.isoformat())
        self.assertEqual(cached_bgdb_game(db, GAME_ID, now + timedelta(hours=23))[0], alternative)
        self.assertIsNone(cached_bgdb_game(db, GAME_ID, now + timedelta(days=1)))
        game = load_metadata(db)["azul"]
        self.assertEqual(game["mechanics"], ["BGG mechanic"])
        self.assertEqual(game["themes"], ["Abstract"])
        self.assertIn("BGG: 40 min", duration_text(game))
        self.assertIn("Board Game Database: 30–45 min", duration_text(game))
        self.assertTrue(duration_under(game, 45, "Preferred"))
        self.assertFalse(duration_under(game, 45, "Board Game Database"))
        self.assertTrue(duration_under(game, 46, "Board Game Database"))
        summaries = duration_summaries([{"title": "Azul", "share": 1.0}], {"azul": game})
        self.assertEqual(summaries["BGG"]["max"], 40)
        self.assertEqual((summaries["Board Game Database"]["min"], summaries["Board Game Database"]["max"]), (30, 45))
        self.assertEqual(json.loads(db.execute("SELECT data FROM metadata").fetchone()[0]), legacy)
        db.close()

    def test_missing_upper_bound_and_separate_averages(self):
        db = connect(":memory:")
        save_bgdb_game(db, "A", {"id": GAME_ID, "title": "A", "duration_min": 30, "duration_max": None})
        game = load_metadata(db)["a"]
        self.assertIn("at least 30", duration_text(game))
        self.assertFalse(duration_under(game, 60, "Board Game Database"))
        summary = duration_summaries([{"title": "A", "share": 1.0}], {"a": game})
        self.assertEqual(summary["Board Game Database"]["min"], 30)
        self.assertIsNone(summary["Board Game Database"]["max"])
        save_bgdb_game(db, "A", {"id": GAME_ID, "title": "A", "duration_min": None, "duration_max": 45})
        game = load_metadata(db)["a"]
        self.assertIn("up to 45", duration_text(game))
        summary = duration_summaries([{"title": "A", "share": 1.0}], {"a": game})
        self.assertIsNone(summary["Board Game Database"]["min"])
        self.assertEqual(summary["Board Game Database"]["max"], 45)
        db.close()


if __name__ == "__main__":
    unittest.main()
