import io
import json
import os
import re
import shutil
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog import ROOT, Badge, load_catalog, validate_assets
from check_missing import create_issues, reminders
from generate import render, write_pages
from import_badges import group_months, parser_for_import, run
from validate import validate_pages


class CatalogTests(unittest.TestCase):
    def setUp(self):
        # A miniature independent catalog, with real image files from the archive.
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.incoming = self.root / "incoming"
        self.incoming.mkdir()
        (self.root / "CONTRIBUTING.md").touch()
        self.epoch = date(2024, 12, 31)
        self.pngs = iter(sorted((ROOT / "badges").rglob("*.png"), key=lambda p: p.stat().st_size))
        self.gif = next((ROOT / "badges").rglob("*.gif"))
        self.add("monthly/2024", "2024-12", year=2024, month=12)
        self.add("annual/2024", "2024-050-days", year=2024, days=50)
        self.add("submission-days", "0365-days", days=365)
        self.add("study-plans", "plan", name="Plan", status="available")
        self.add(
            "quests",
            "event",
            name="Event",
            quest="Some quest",
            status="available",
            starts_on="2024-02-29",
            ends_on="2024-03-02",
        )
        self.add("contests", "contest", name="Contest", rank=1, requirement="Top 5%", status="available")
        self.badges = load_catalog(self.root)

    def add(self, folder, stem, **fields):
        directory = self.root / "badges" / folder
        directory.mkdir(parents=True)
        image = next(self.pngs)
        shutil.copyfile(image, directory / f"{stem}.png")
        data = [{"id": stem, "original": {"png": image.name}, **fields}]
        (directory / "badges.json").write_text(json.dumps(data), encoding="utf-8")

    def import_files(self, *args):
        with redirect_stdout(io.StringIO()) as messages:
            run(parser_for_import().parse_args(list(map(str, args))), self.root)
        return messages.getvalue()

    def test_rollover_without_new_artwork(self):
        dec = render(self.badges, self.epoch, self.root)[Path("README.md")]
        self.assertIn('href="#badge-monthly-2024-12"', dec)
        self.assertIn('href="#badge-annual-2024-050-days"', dec)
        jan = render(self.badges, date(2025, 1, 1), self.root)
        current, archive = jan[Path("README.md")].split('<a name="archive"></a>')
        self.assertIn("January 2025", current)
        self.assertIn("Help add this month’s artwork", current)
        self.assertIn('<a name="lifetime-milestones"></a>Lifetime milestones', current)
        self.assertIn("0365-days.png", current)
        for filename in ("2024-12.png", "2024-050-days.png"):
            self.assertNotIn(filename, current)
            self.assertIn(filename, archive)
        self.assertIn("badges/monthly/2024/README.md", archive)
        self.assertNotIn("Current", jan[Path("badges/annual/README.md")])

    def test_directory_has_one_row_per_badge_and_only_available_shortcuts(self):
        for when in (date(2024, 2, 29), self.epoch, date(2025, 1, 1)):
            page = render(self.badges, when, self.root)[Path("README.md")]
            self.assertEqual(page.count("<table>"), 1)
            self.assertEqual(page.count("</table>"), 1)
            table = page.split("<table>")[1].split("</table>")[0]
            self.assertEqual(
                re.findall(r'<th align="\w+">([^<]+)</th>', table),
                ["Badge", "Name", "How to earn", "Status"],
            )
            self.assertIn('<th colspan="4" align="left"><a name="current-challenges">', table)
            self.assertNotIn("\n\n", table)
            rows = re.findall(r'<tr><td align="center"><a name="([^"]+)"></a>(.+?)</tr>', table)
            self.assertEqual(len(rows), len(self.badges))
            for _, row in rows:
                self.assertEqual(row.count("</td>"), 4)
            shortcuts = re.findall(r'<a href="#([^"]+)"><img [^>]*src="([^"]+)"', page)
            self.assertEqual([a for a, _ in shortcuts], [a for a, row in rows if "✅&nbsp;Available" in row])
            for anchor, image in shortcuts:
                self.assertIn(f'src="{image}"', dict(rows)[anchor])
            self.assertIn("<strong>50 distinct days</strong> in 2024", table)
            self.assertIn("<strong>365 distinct days</strong> across all years", table)
            self.assertIn("<strong>December 2024</strong>", table)

    def test_broken_jump_links_fail_validation(self):
        pages = render(self.badges, self.epoch, self.root)
        with redirect_stdout(io.StringIO()):
            write_pages(pages, self.root)
        path = Path("README.md")
        original = pages[path]
        for target in ("#badge-study-plans-plan", "#lifetime-milestones"):
            pages[path] = original.replace(target, "#missing")
            with self.assertRaisesRegex(ValueError, "Broken jump link"):
                validate_pages(pages, self.root)
        pages[path] = original + '<a name="badge-study-plans-plan"></a>'
        with self.assertRaisesRegex(ValueError, "Duplicate anchor"):
            validate_pages(pages, self.root)

    def test_thumbnail_is_shared_by_index_and_row_but_links_to_original(self):
        badge = next(b for b in self.badges if b.category == "monthly")
        path = Path("README.md")
        original = render(self.badges, self.epoch, self.root)[path]
        self.assertEqual(original.count(f'src="{badge.png.as_posix()}"'), 2)
        dest = self.root / badge.thumbnail
        dest.parent.mkdir(parents=True)
        shutil.copyfile(next((ROOT / "thumbnails").rglob("*.webp")), dest)
        pages = render(self.badges, self.epoch, self.root)
        self.assertEqual(pages[path].count(f'src="{badge.thumbnail.as_posix()}"'), 2)
        self.assertIn(f'href="{badge.png.as_posix()}"', pages[path])
        self.assertNotIn(".webp", pages[badge.directory / "README.md"])
        with redirect_stdout(io.StringIO()):
            write_pages(pages, self.root)
        validate_pages(pages, self.root)

    def test_monthly_eligibility_and_leap_day(self):
        feb = Badge(Path("badges/monthly/2024"), {"month": 2, "year": 2024})
        for when, status in [
            (date(2024, 1, 1), "upcoming"),
            (date(2024, 2, 29), "available"),
            (date(2024, 3, 1), "recoverable"),
            (date(2025, 1, 1), "ended"),
        ]:
            self.assertEqual(feb.status(when), status)

    def test_campaign_window_is_inclusive(self):
        for when, heading in [
            ("2024-02-28", "Upcoming"),
            ("2024-02-29", "Available"),
            ("2024-03-02", "Available"),
            ("2024-03-03", "Past campaigns"),
        ]:
            page = render(self.badges, date.fromisoformat(when), self.root)[Path("badges/quests/README.md")]
            self.assertIn(f"## {heading}", page)

    def test_write_is_idempotent_and_stale_pages_fail(self):
        pages = render(self.badges, self.epoch, self.root)
        with redirect_stdout(io.StringIO()):
            write_pages(pages, self.root)
        validate_pages(pages, self.root)
        with redirect_stdout(io.StringIO()) as changes:
            write_pages(render(self.badges[::-1], self.epoch, self.root), self.root)
        self.assertEqual(changes.getvalue(), "")
        (self.root / "README.md").write_text("outdated")
        with self.assertRaisesRegex(ValueError, "generate.py"):
            validate_pages(pages, self.root)
        (self.root / "CONTRIBUTING.md").unlink()
        with self.assertRaisesRegex(ValueError, "Broken link"):
            validate_pages(pages, self.root)

    def test_month_formats_and_overrides(self):
        for filename in ["1.png", "01.png", "2027-1.gif", "202701.gif", "dcc-2027-1.png"]:
            self.assertIn(1, group_months([Path(filename)], 2027, {}))
        for invalid in ["2026-01.png", "13.gif", "202700.gif", "large.png"]:
            with self.assertRaises(ValueError):
                group_months([Path(invalid)], 2027, {})
        self.assertIn(4, group_months([Path("unknown.png")], 2027, {"unknown.png": 4}))

    def test_partial_year_import_and_navigation(self):
        png = self.incoming / "large.png"
        shutil.copyfile(next(self.pngs), png)
        shutil.copyfile(self.gif, self.incoming / "202501.gif")
        mapping = self.incoming / "months.json"
        mapping.write_text('{"large.png": 1}')
        args = ["monthly", 2025, self.incoming, "--mapping", mapping]
        self.import_files(*args, "--dry-run")
        directory = self.root / "badges/monthly/2025"
        self.assertFalse(directory.exists())
        self.assertIn("Months still missing", self.import_files(*args))
        self.assertEqual(png.read_bytes(), (directory / "2025-01.png").read_bytes())
        self.assertEqual(
            json.loads((directory / "badges.json").read_text())[0]["original"],
            {"png": "large.png", "gif": "202501.gif"},
        )
        badges = load_catalog(self.root)
        validate_assets(badges, self.root)
        pages = render(badges, date(2025, 1, 1), self.root)
        self.assertIn('href="#badge-monthly-2025-01"', pages[Path("README.md")])
        self.assertIn("2025-01.gif", pages[Path("badges/monthly/2025/README.md")])
        self.assertIn('<a name="lifetime-milestones"></a>Lifetime milestones', pages[Path("README.md")])
        self.assertIn("../2025/README.md", pages[Path("badges/monthly/2024/README.md")])
        with self.assertRaisesRegex(ValueError, "Duplicate ID"):
            self.import_files(*args)

    def test_annual_and_named_imports(self):
        path = self.incoming / "原图.png"
        shutil.copyfile(next(self.pngs), path)
        self.import_files("annual", 2024, 100, self.incoming, "--png-url", "https://example.org/art.png")
        annual = self.root / "badges/annual/2024"
        self.assertEqual((annual / "2024-100-days.png").read_bytes(), path.read_bytes())
        self.assertIn("https://example.org/art.png", (annual / "badges.json").read_text())
        shutil.copyfile(next(self.pngs), path)
        self.import_files("study-plan", "--name", "A | <test>", "--png", path)
        plan = self.root / "badges/study-plans/README.md"
        self.assertIn("a-test.png", plan.read_text())
        self.assertIn("A &#124; &lt;test&gt;", plan.read_text())
        self.assertNotIn("<test>", plan.read_text())

    def test_failed_batch_does_not_copy_any_files(self):
        shutil.copyfile(next(self.pngs), self.incoming / "1.png")
        (self.incoming / "2.png").write_bytes(b"not a PNG")
        with self.assertRaisesRegex(ValueError, "Invalid or incomplete"):
            self.import_files("monthly", 2025, self.incoming)
        self.assertFalse((self.root / "badges/monthly/2025").exists())

    def test_quest_contest_and_lifetime_imports(self):
        png = self.incoming / "new.png"
        for args in [
            ["quest", "--name", "Expedition", "--quest", "The Trip", "--ends-on", "2024-12-30"],
            ["contest", "--name", "Rank Two", "--requirement", "Top 1%", "--rank", 2],
            ["submission-days", 1000],
        ]:
            shutil.copyfile(next(self.pngs), png)
            self.import_files(*args, "--png", png)
        badges = load_catalog(self.root)
        validate_assets(badges, self.root)
        pages = render(badges, self.epoch, self.root)
        quests = pages[Path("badges/quests/README.md")]
        self.assertIn("The Trip", quests.split("## Past campaigns")[1])
        contests = pages[Path("badges/contests/README.md")]
        self.assertLess(contests.index("contest.png"), contests.index("rank-two.png"))
        lifetime = pages[Path("badges/submission-days/README.md")]
        self.assertLess(lifetime.index("0365-days.png"), lifetime.index("1000-days.png"))

    def test_missing_and_duplicate_assets(self):
        validate_assets(self.badges, self.root)
        orphan = self.root / "badges/contests/extra.png"
        orphan.touch()
        with self.assertRaisesRegex(ValueError, "Unreferenced"):
            validate_assets(self.badges, self.root)
        orphan.unlink()
        target = self.root / "badges/contests/contest.png"
        shutil.copyfile(self.root / "badges/quests/event.png", target)
        with self.assertRaisesRegex(ValueError, "Duplicate artwork"):
            validate_assets(self.badges, self.root)
        target.unlink()
        with self.assertRaisesRegex(ValueError, "Missing image"):
            validate_assets(self.badges, self.root)

    def test_invalid_records(self):
        row = next(b for b in self.badges if b.category == "monthly")
        for change in [
            {"month": 13},
            {"id": "../foo"},
            {"year": 2023},
            {"month": True},
            {"original": {"png": "../file.png"}},
            {"variants": [{"file": "../x.gif"}]},
            {"sources": {"png": "file:///private"}},
            {"unknown": True},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                Badge(row.directory, {**row.data, **change}).validate()

    def test_reminders_use_day_of_year_and_only_missing_goals(self):
        def keys(when):
            return {key for key, _, _ in reminders(self.badges, date.fromisoformat(when))}

        self.assertNotIn("annual-2024-100", keys("2024-04-08"))
        self.assertIn("annual-2024-100", keys("2024-04-09"))
        self.assertNotIn("annual-2024-50", keys("2024-12-31"))
        self.assertNotIn("monthly-2025", keys("2024-11-30"))
        self.assertIn("monthly-2025", keys("2024-12-01"))

    @patch.dict(os.environ, GITHUB_REPOSITORY="example/catalog")
    @patch("check_missing.subprocess.run")
    @patch("check_missing.subprocess.check_output", return_value="<!-- badge-check:monthly-2025 -->")
    def test_reminders_skip_previously_reported_gaps(self, listing, create):
        create_issues([("monthly-2025", "Old", "Old"), ("annual-2025-50", "New", "New")])
        self.assertIn("state=all", " ".join(listing.call_args.args[0]))
        create.assert_called_once()
        self.assertIn("<!-- badge-check:annual-2025-50 -->", create.call_args.args[0][-1])


if __name__ == "__main__":
    unittest.main()
