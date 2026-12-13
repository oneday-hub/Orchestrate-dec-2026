import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from layer1.limit_loader import _limit_status, load_limit_groups
from layer1.brief_loader import resolve_campaign_brief
from layer1.report_loader import classify_measurement_report


class PointInTimeTests(unittest.TestCase):
    def test_limit_requires_both_known_and_effective(self):
        row = {
            "reported_on": "2026-06-03",
            "effective_on": "2026-06-06",
        }
        self.assertEqual(_limit_status(row, "2026-06-05"), "known_future_effective")

    def test_late_report_is_not_known_at_cutoff(self):
        row = {
            "reported_on": "2026-06-06",
            "effective_on": "2026-06-03",
        }
        self.assertEqual(_limit_status(row, "2026-06-05"), "future_report")

    def test_active_limit_must_be_known_and_effective(self):
        row = {
            "reported_on": "2026-06-03",
            "effective_on": "2026-06-03",
        }
        self.assertEqual(_limit_status(row, "2026-06-05"), "active_candidate")

    def test_pending_secondary_is_not_zero(self):
        row = {
            "reported_on": "2026-06-05",
            "settles_on": "2026-06-08",
            "numerator": None,
            "denominator": 28,
        }
        self.assertEqual(
            classify_measurement_report(
                row, "2026-06-05", value_field="numerator", denominator_field="denominator"
            ),
            "pending",
        )

    def test_future_report_excluded_even_if_value_exists(self):
        row = {
            "reported_on": "2026-06-08",
            "settles_on": None,
            "numerator": 0,
            "denominator": 28,
        }
        self.assertEqual(
            classify_measurement_report(
                row, "2026-06-05", value_field="numerator", denominator_field="denominator"
            ),
            "future",
        )

    def test_measured_zero_is_confirmed(self):
        row = {
            "reported_on": "2026-06-04",
            "settles_on": None,
            "numerator": 0,
            "denominator": 28,
        }
        self.assertEqual(
            classify_measurement_report(
                row, "2026-06-05", value_field="numerator", denominator_field="denominator"
            ),
            "confirmed",
        )

    def test_zero_denominator_is_unavailable(self):
        row = {
            "reported_on": "2026-06-04",
            "settles_on": None,
            "numerator": 0,
            "denominator": 0,
        }
        self.assertEqual(
            classify_measurement_report(
                row, "2026-06-05", value_field="numerator", denominator_field="denominator"
            ),
            "unavailable",
        )

    def test_latest_known_and_effective_version_wins_but_future_release_waits(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dataset = Path(temp_dir)
            db_path = dataset / "ad_limits.sqlite"
            # sqlite3.Connection.__exit__ commits/rolls back but does NOT close.
            # closing() guarantees Windows can remove the temporary database.
            with closing(sqlite3.connect(db_path)) as connection:
                with connection:
                    connection.execute("""
                        CREATE TABLE ad_limits (
                            limit_id TEXT PRIMARY KEY,
                            scope_id TEXT NOT NULL,
                            ad_id TEXT NOT NULL,
                            max_spend_usd REAL,
                            remaining_capacity INTEGER,
                            effective_on TEXT NOT NULL,
                            reported_on TEXT NOT NULL,
                            reason TEXT NOT NULL
                        )
                    """)
                    connection.executemany(
                        "INSERT INTO ad_limits VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        [
                            ("L1", "S1", "A1", 100.0, None, "2026-05-01", "2026-05-01", "Earlier provisional clearance."),
                            ("L2", "S1", "A1", 60.0, None, "2026-05-04", "2026-05-04", "Signed clearance supersedes provisional."),
                            ("L3", "S1", "A1", 140.0, None, "2026-06-10", "2026-05-30", "Next allocation window."),
                        ],
                    )

            groups = load_limit_groups(dataset, ["S1"], "2026-06-05")
            self.assertEqual(len(groups), 1)
            self.assertEqual(groups[0].active_record["limit_id"], "L2")
            self.assertEqual(groups[0].active_record["max_spend_usd"], 60.0)
            self.assertEqual([r["limit_id"] for r in groups[0].known_future_records], ["L3"])

    def test_zero_latest_limit_does_not_fall_back_to_older_positive_limit(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dataset = Path(temp_dir)
            db_path = dataset / "ad_limits.sqlite"
            with closing(sqlite3.connect(db_path)) as connection:
                with connection:
                    connection.execute("""
                        CREATE TABLE ad_limits (
                            limit_id TEXT PRIMARY KEY, scope_id TEXT NOT NULL,
                            ad_id TEXT NOT NULL, max_spend_usd REAL,
                            remaining_capacity INTEGER, effective_on TEXT NOT NULL,
                            reported_on TEXT NOT NULL, reason TEXT NOT NULL
                        )
                    """)
                    connection.executemany(
                        "INSERT INTO ad_limits VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        [
                            ("L1", "S1", "A1", 160.0, None, "2026-05-01", "2026-05-01", "Provisional allocation."),
                            ("L2", "S1", "A1", 0.0, 0, "2026-05-05", "2026-05-05", "Updated operations approval: no availability."),
                            ("L3", "S1", "A1", 160.0, None, "2026-05-11", "2026-05-06", "Next release."),
                        ],
                    )

            groups = load_limit_groups(dataset, ["S1"], "2026-05-06")
            self.assertEqual(groups[0].active_record["limit_id"], "L2")
            self.assertEqual(groups[0].active_record["max_spend_usd"], 0.0)
            self.assertEqual([r["limit_id"] for r in groups[0].known_future_records], ["L3"])


class BriefResolutionTests(unittest.TestCase):
    def test_resolves_markdown_bold_campaign_id_label(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dataset = Path(temp_dir)
            brief_dir = dataset / "campaign_briefs"
            brief_dir.mkdir()
            (brief_dir / "starbucks.md").write_text(
                "# Starbucks\n\n- **Campaign ID** `campaign_03`\n",
                encoding="utf-8",
            )
            campaign_ads = [{"brand": "Starbucks", "ad_source": "campaign"}]

            brand, brief_path, text = resolve_campaign_brief(
                dataset, "campaign_03", campaign_ads
            )

            self.assertEqual(brand, "Starbucks")
            self.assertEqual(Path(brief_path).name, "starbucks.md")
            self.assertIn("campaign_03", text)

    def test_rejects_conflicting_campaign_ids_in_brief(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dataset = Path(temp_dir)
            brief_dir = dataset / "campaign_briefs"
            brief_dir.mkdir()
            (brief_dir / "starbucks.md").write_text(
                "- **Campaign ID** `campaign_03`\n"
                "- **Campaign ID** `campaign_99`\n",
                encoding="utf-8",
            )
            campaign_ads = [{"brand": "Starbucks", "ad_source": "campaign"}]

            with self.assertRaisesRegex(ValueError, "conflicting campaign IDs"):
                resolve_campaign_brief(dataset, "campaign_03", campaign_ads)


class BriefFilenameIndependenceTests(unittest.TestCase):
    def _resolve(self, brand, filename, campaign_id):
        with tempfile.TemporaryDirectory() as temp_dir:
            dataset = Path(temp_dir)
            brief_dir = dataset / "campaign_briefs"
            brief_dir.mkdir()
            text = (
                f"# {brand} Campaign Brief\n\n"
                f"- **Campaign ID** `{campaign_id}`\n"
            )
            (brief_dir / filename).write_text(text, encoding="utf-8")
            ads = [{"brand": brand, "ad_source": "campaign"}]
            return resolve_campaign_brief(dataset, campaign_id, ads)

    def test_resolves_att_using_campaign_id_not_brand_slug(self):
        brand, path, text = self._resolve("AT&T", "att.md", "campaign_att")
        self.assertEqual(brand, "AT&T")
        self.assertTrue(path.endswith("att.md"))
        self.assertIn("campaign_att", text)

    def test_resolves_barnes_and_noble_using_campaign_id(self):
        brand, path, _ = self._resolve(
            "Barnes & Noble", "barnes-and-noble.md", "campaign_bn"
        )
        self.assertEqual(brand, "Barnes & Noble")
        self.assertTrue(path.endswith("barnes-and-noble.md"))

    def test_resolves_curly_apostrophe_brand_using_campaign_id(self):
        brand, path, _ = self._resolve(
            "Hershey’s", "hersheys.md", "campaign_hershey"
        )
        self.assertEqual(brand, "Hershey’s")
        self.assertTrue(path.endswith("hersheys.md"))

    def test_rejects_duplicate_campaign_id_across_briefs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dataset = Path(temp_dir)
            brief_dir = dataset / "campaign_briefs"
            brief_dir.mkdir()
            content = "# Client\n\n- **Campaign ID** `campaign_dup`\n"
            (brief_dir / "first.md").write_text(content, encoding="utf-8")
            (brief_dir / "second.md").write_text(content, encoding="utf-8")
            ads = [{"brand": "Client", "ad_source": "campaign"}]

            with self.assertRaisesRegex(ValueError, "Ambiguous campaign brief"):
                resolve_campaign_brief(dataset, "campaign_dup", ads)


if __name__ == "__main__":
    unittest.main()
