import io
import json
import sqlite3
import unittest
from datetime import date
from pathlib import Path
import sys

from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import connect, import_plays, import_trait_workbook, load_metadata, parse_bga, parse_trait_workbook, parse_workbook, profile, traits


class PrototypeTests(unittest.TestCase):
    def test_bundled_workbook_defaults_and_source_precedence(self):
        catalog = parse_trait_workbook((Path(__file__).resolve().parents[1] / "assets" / "BGG-GameTitles-Themed.xlsx").read_bytes())
        db = connect(":memory:")
        game = load_metadata(db, catalog)["castle combo"]
        self.assertEqual(game["themes"], ["Medieval kingdom"])
        self.assertIn("tableau building", game["descriptors"])
        self.assertEqual(game["mechanics"], [])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM external_metadata").fetchone()[0], 0)

        book = Workbook()
        book.active.append(["Game Title", "Theme", "Descriptive terms"])
        book.active.append(["Castle Combo", "User theme", None])
        content = io.BytesIO()
        book.save(content)
        import_trait_workbook(db, content.getvalue())
        game = load_metadata(db, catalog)["castle combo"]
        self.assertEqual(game["themes"], ["User theme"])
        self.assertIn("tableau building", game["descriptors"])
        book.active.cell(row=2, column=3, value="custom term")
        content = io.BytesIO()
        book.save(content)
        import_trait_workbook(db, content.getvalue())
        self.assertEqual(load_metadata(db, catalog)["castle combo"]["descriptors"], ["custom term"])

        db.execute("INSERT INTO external_metadata VALUES (?,?,?,?,?)", (
            "Castle Combo", "Board Game Database", "42",
            json.dumps({"title": "Castle Combo", "themes": ["Database theme"]}), "2025-01-01"))
        self.assertEqual(load_metadata(db, catalog)["castle combo"]["themes"], ["Database theme"])
        db.execute("INSERT INTO metadata VALUES (?,?,?)", (
            "Castle Combo", 42, json.dumps({"title": "Castle Combo", "themes": ["BGG theme"]})))
        game = load_metadata(db, catalog)["castle combo"]
        self.assertEqual(game["themes"], ["BGG theme"])
        self.assertEqual(game["descriptors"], ["custom term"])
        self.assertEqual(len(game["sources"]), 4)
        db.close()

    def test_standalone_bga_import(self):
        html = b"""
        <a href="/gamestats?player=42">profile</a><table>
        <tr><td><a class="table_name" href="?table=123">Example</a></td>
          <td><span class="smalltext">12/05/2026 at 12:00</span></td>
          <td><div class="simple-score-entry"><a href="/player?id=42">Player</a>
          <span class="rank">Winner</span></div></td><td></td></tr>
        <tr><td><a class="table_name" href="?table=456">Another</a></td>
          <td><span class="smalltext">12/04/2026</span></td>
          <td><div class="simple-score-entry"><a href="/player?id=42">Player</a>
          <span class="rank">1st</span></div></td>
          <td><span class="smalltext">Table abandoned</span></td></tr>
        </table>
        """
        plays = parse_bga(html)
        self.assertEqual([(play["title"], play["played"], play["abandoned"]) for play in plays],
                         [("Example", "2026-12-05", False), ("Another", "2026-12-04", True)])

    def test_theme_workbook_import_keeps_descriptions_distinct_and_local(self):
        book = Workbook()
        book.active.append(["index", "Game Title", "Theme", "Descriptive terms"])
        book.active.append([0, "Castle Combo", "Medieval kingdom", "card combo, drafting, Card Combo"])
        output = io.BytesIO()
        book.save(output)
        db = connect(":memory:")
        self.assertEqual(import_trait_workbook(db, output.getvalue()), 1)
        self.assertEqual(import_trait_workbook(db, output.getvalue()), 1)
        game = load_metadata(db)["castle combo"]
        self.assertEqual(game["themes"], ["Medieval kingdom"])
        self.assertEqual(game["descriptors"], ["card combo", "drafting"])
        self.assertEqual(game["mechanics"], [])
        self.assertIsNone(game["duration"])
        self.assertIn("Provided workbook", game["sources"])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM external_metadata").fetchone()[0], 1)
        top = [{"title": "Castle Combo", "share": 1.0}]
        self.assertAlmostEqual(traits(top, {"castle combo": game}, "descriptors")["drafting"][0][1], 0.5)
        book.active.append([1, "castle combo", "Different theme", "other"])
        duplicate = io.BytesIO()
        book.save(duplicate)
        with self.assertRaisesRegex(ValueError, "duplicates"):
            import_trait_workbook(db, duplicate.getvalue())
        self.assertEqual(load_metadata(db)["castle combo"]["themes"], ["Medieval kingdom"])
        db.execute("INSERT INTO metadata VALUES (?,?,?)", ("Castle Combo", 42, json.dumps(
            {"title": "Castle Combo", "themes": ["BGG theme"], "mechanics": ["BGG mechanic"]})))
        combined = load_metadata(db)["castle combo"]
        self.assertEqual(combined["themes"], ["BGG theme"])
        self.assertEqual(combined["descriptors"], ["card combo", "drafting"])
        self.assertEqual(combined["mechanics"], ["BGG mechanic"])
        db.close()

    def test_sample_and_deduplication(self):
        sample = Path(__file__).resolve().parents[2] / "Surrealmojo's games history • Board Game Arena2026-12-5.html"
        if not sample.exists():
            self.skipTest("Sample export not available")
        games = parse_bga(sample.read_bytes())
        self.assertEqual(len(games), 260)
        self.assertEqual(sum(g["abandoned"] for g in games), 5)
        db = connect(":memory:")
        self.assertEqual(import_plays(db, games), 260)
        self.assertEqual(import_plays(db, games), 0)
        self.assertEqual(len(profile(games, date(2000, 1, 1), date(2100, 1, 1))), 10)
        db.close()

    def test_workbook_dates_and_table_ids(self):
        book = Workbook()
        book.active.append(["Table ID", "Game Title", "Date Played", "Result"])
        book.active.append(["42", "A", date(2026, 1, 2), "abandoned"])
        book.active.append([None, "B", None, None])
        out = io.BytesIO()
        book.save(out)
        plays = parse_workbook(out.getvalue())
        self.assertEqual(plays[0]["source"], "bga")
        self.assertEqual(plays[0]["played"], "2026-01-02")
        self.assertTrue(plays[0]["abandoned"])
        self.assertIsNone(plays[1]["played"])

    def test_range_excludes_undated_and_abandoned(self):
        plays = [
            {"title": "A", "played": "2025-01-01", "abandoned": False},
            {"title": "A", "played": None, "abandoned": False},
            {"title": "B", "played": "2025-01-01", "abandoned": True},
        ]
        self.assertEqual(profile(plays)[0]["plays"], 2)
        filtered = profile(plays, date(2025, 1, 1), date(2025, 1, 1))
        self.assertEqual(filtered[0]["plays"], 1)
        self.assertEqual(len(filtered), 1)
        self.assertAlmostEqual(filtered[0]["share"], 1)

    def test_trait_contribution_is_divided_between_tags(self):
        top = [{"title": "A", "share": 0.6}, {"title": "B", "share": 0.4}]
        metadata = {"a": {"mechanics": ["Drafting", "Trading"]}, "b": {"mechanics": ["Drafting"]}}
        result = traits(top, metadata, "mechanics")
        self.assertAlmostEqual(sum(value for _, value in result["Drafting"]), 0.7)
        self.assertAlmostEqual(sum(value for _, value in result["Trading"]), 0.3)


if __name__ == "__main__":
    unittest.main()
