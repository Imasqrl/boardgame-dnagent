import io
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import connect, import_plays, import_trait_workbook


class VisualFlowTests(unittest.TestCase):
    def test_hosted_profile_uses_bundled_workbook_without_import(self):
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=30).run()
        db = connect(Path(app.session_state["_dnagent_tempdir"].name) / "profile.db")
        import_plays(db, [{"source": "manual", "play_id": "1", "title": "Castle Combo",
                           "played": "2025-01-01", "player_count": 2, "abandoned": False, "thumbnail": None}])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM external_metadata").fetchone()[0], 0)
        db.close()
        app.session_state["navigation"] = "My gaming DNA"
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any("The Medieval Kingdom Explorer" in item.value for item in app.header))
        self.assertTrue(any("card combo" in item.value for item in app.markdown))
        self.assertTrue(any("Medieval kingdom" in item.value for item in app.markdown))
        app.session_state["navigation"] = "Explore strands"
        app.run()
        next(item for item in app.radio if item.label == "Trait").set_value("Descriptive terms").run()
        self.assertFalse(app.exception)
        self.assertIn("tableau building", next(item for item in app.selectbox if item.label == "Choose a strand").options)

    def test_hosted_sessions_have_separate_temporary_histories(self):
        with tempfile.TemporaryDirectory() as directory:
            local_path = Path(directory) / "local.db"
            with patch.dict(os.environ, {"DNAGENT_DATABASE": str(local_path)}):
                first = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=30).run()
                second = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=30).run()
                self.assertFalse(first.exception)
                self.assertFalse(second.exception)
                first_dir = first.session_state["_dnagent_tempdir"].name
                second_dir = second.session_state["_dnagent_tempdir"].name
                self.assertNotEqual(first_dir, second_dir)
                db = connect(Path(first_dir) / "profile.db")
                import_plays(db, [{"source": "manual", "play_id": "1", "title": "Private game",
                                   "played": "2025-01-01", "player_count": 2, "abandoned": False, "thumbnail": None}])
                db.close()
                first.run()
                second.run()
                self.assertEqual(first.session_state["_dnagent_tempdir"].name, first_dir)
                self.assertFalse(next(item for item in first.button if item.label == "Analyze my gaming DNA").disabled)
                self.assertTrue(next(item for item in second.button if item.label == "Analyze my gaming DNA").disabled)
                self.assertFalse(local_path.exists())
                self.assertTrue(any("hosting server" in item.value for item in first.info))

    def test_profile_and_strands_use_workbook_descriptions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.db"
            db = connect(path)
            import_plays(db, [{"source": "manual", "play_id": "1", "title": "Castle Combo",
                               "played": "2025-01-01", "player_count": 2, "abandoned": False, "thumbnail": None}])
            book = Workbook()
            book.active.append(["Game Title", "Theme", "Descriptive terms"])
            book.active.append(["Castle Combo", "Medieval kingdom", "card combo, drafting"])
            content = io.BytesIO()
            book.save(content)
            import_trait_workbook(db, content.getvalue())
            db.close()
            with patch.dict(os.environ, {"DNAGENT_DATABASE": str(path)}):
                app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
                app.session_state["navigation"] = "My gaming DNA"
                app.run()
                self.assertFalse(app.exception)
                self.assertTrue(any("The Medieval Kingdom Explorer" in item.value for item in app.header))
                self.assertTrue(any("card combo" in item.value for item in app.markdown))
                self.assertTrue(any("Medieval kingdom" in item.value for item in app.markdown))
                self.assertTrue(any("Top mechanics:** Not yet available" in item.value for item in app.markdown))
                app.session_state["navigation"] = "Explore strands"
                app.run()
                next(item for item in app.radio if item.label == "Trait").set_value("Descriptive terms").run()
                self.assertFalse(app.exception)
                self.assertEqual(next(item for item in app.selectbox if item.label == "Choose a strand").value, "card combo")

    def test_metadata_requires_explicit_search_and_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.db"
            db = connect(path)
            import_plays(db, [{"source": "manual", "play_id": "1", "title": "Azul",
                               "played": "2025-01-01", "player_count": 2, "abandoned": False, "thumbnail": None}])
            db.close()
            identifier = "4385bb8a-6ce6-44fc-9880-160baab157b1"
            match = {"id": identifier, "title": "Azul", "year": 2017, "kind": "game", "approximate": False}
            game = {"id": identifier, "title": "Azul", "mechanics": ["Drafting"], "themes": ["Abstract"],
                    "duration_min": 30, "duration_max": 45, "min_players": 2, "max_players": 4, "year": 2017}
            with patch.dict(os.environ, {"DNAGENT_DATABASE": str(path)}), \
                 patch("bgdb.search", return_value=[match]) as search, \
                 patch("bgdb.game_details", return_value=game) as details:
                app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
                app.session_state["navigation"] = "Game metadata"
                app.run()
                self.assertFalse(app.exception)
                search.assert_not_called()
                details.assert_not_called()
                next(item for item in app.segmented_control if item.label == "Metadata source").set_value("Board Game Database").run()
                next(item for item in app.selectbox if item.label.startswith("Match an imported")).select("Azul").run()
                search.assert_not_called()
                next(item for item in app.button if item.label == "Search selected source").click().run()
                search.assert_called_once_with("Azul")
                details.assert_not_called()
                next(item for item in app.selectbox if item.label == "Confirm the correct game").select(0).run()
                next(item for item in app.button if item.label == "Save this match").click().run()
                self.assertFalse(app.exception)
                details.assert_called_once_with(identifier)
                self.assertTrue(any("Saved Azul" in item.value for item in app.success))
                app.run()
                next(item for item in app.button if item.label == "Search selected source").click().run()
                next(item for item in app.selectbox if item.label == "Confirm the correct game").select(0).run()
                next(item for item in app.button if item.label == "Save this match").click().run()
                details.assert_called_once()
                self.assertTrue(any("Reused the recent local cache" in item.value for item in app.success))
                app.session_state["navigation"] = "My gaming DNA"
                app.run()
                self.assertFalse(app.exception)
                self.assertTrue(any("Board Game Database: 30–45 min range" in item.value for item in app.caption))
                self.assertTrue(any("theboardgamedb.com" in item.value for item in app.caption))
                app.session_state["navigation"] = "Game Oracle"
                app.run()
                app.number_input(key="oracle_duration").set_value(45)
                next(item for item in app.selectbox if item.label == "Duration source").select("Board Game Database")
                next(item for item in app.button if item.label == "Find games").click().run()
                self.assertFalse(app.exception)
                self.assertTrue(any("No catalog games match" in item.value for item in app.info))
                app.number_input(key="oracle_duration").set_value(46)
                next(item for item in app.button if item.label == "Find games").click().run()
                self.assertTrue(any("Board Game Database: 30–45 min" in item.value for item in app.markdown))
            db = connect(path)
            self.assertEqual(db.execute("SELECT source_id FROM external_metadata").fetchone()[0], identifier)
            db.close()

    def test_landing_analysis_keeps_the_selected_date_range(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.db"
            db = connect(path)
            import_plays(db, [
                {"source": "manual", "play_id": "1", "title": "Old game", "played": "2024-01-01",
                 "player_count": None, "abandoned": False, "thumbnail": None},
                {"source": "manual", "play_id": "2", "title": "New game", "played": "2025-01-01",
                 "player_count": None, "abandoned": False, "thumbnail": None},
            ])
            db.close()
            with patch.dict(os.environ, {"DNAGENT_DATABASE": str(path)}):
                app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
                app.radio(key="date_period").set_value("Custom range").run()
                app.date_input(key="dna_start").set_value(date(2025, 1, 1)).run()
                app.date_input(key="dna_end").set_value(date(2025, 12, 31)).run()
                next(button for button in app.button if button.label == "Analyze my gaming DNA").click().run()
                self.assertFalse(app.exception)
                self.assertEqual(app.session_state["navigation"], "My gaming DNA")
                self.assertEqual(app.session_state["dna_start"], date(2025, 1, 1))
                content = [item.value for item in app.markdown]
                self.assertTrue(any("New game" in item for item in content))
                self.assertFalse(any("Old game" in item for item in content))
                self.assertTrue(any("The New game Explorer" in item.value for item in app.header))
                self.assertTrue(any("top games, pictured" in item.value for item in app.caption))


if __name__ == "__main__":
    unittest.main()
