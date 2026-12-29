"""Shared conventions for the badge archive. Paths are relative to the repository."""
import calendar
import hashlib
import json
import re
import struct
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = ("monthly", "annual", "submission-days", "study-plans", "quests", "contests")
DATED = ("monthly", "annual")
STATUSES = ("available", "recoverable", "upcoming", "unverified", "ended", "retired")
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"


def today():
    return datetime.now(timezone.utc).date()


def dated_id(category, year, number):
    if category == "monthly":
        return f"{year}-{number:02d}"
    if category == "annual":
        return f"{year}-{number:03d}-days"
    return f"{number:04d}-days"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and value.strip() == value and bool(value) and value.isprintable()


def original_name(name, ext):
    check(
        text(name) and "/" not in name and "\\" not in name and name.lower().endswith("." + ext),
        f"Invalid original {ext} filename: {name!r}",
    )


def check_url(url):
    if url is not None:
        check(
            text(url) and urlsplit(url).scheme in ("http", "https") and urlsplit(url).hostname,
            f"Invalid source URL: {url!r}",
        )


@dataclass
class Badge:
    directory: Path
    data: dict

    @property
    def category(self):
        return self.directory.parts[1]

    @property
    def id(self):
        return self.data["id"]

    @property
    def png(self):
        return self.directory / f"{self.id}.png"

    @property
    def thumbnail(self):
        return Path("thumbnails") / self.category / f"{self.id}.webp"

    @property
    def name(self):
        if "name" in self.data:
            return self.data["name"]
        if self.category == "monthly":
            return f"{calendar.month_name[self.data['month']]} {self.data['year']} Badge"
        suffix = f" {self.data['year']}" if self.category == "annual" else ""
        return f"{self.data['days']:,} Days Badge{suffix}"

    def assets(self):
        for ext in self.data["original"]:
            yield self.directory / f"{self.id}.{ext}", ext.upper()
        for variant in self.data.get("variants", []):
            yield self.directory / variant["file"], variant["label"]

    def status(self, when):
        if self.category in DATED:
            year = self.data["year"]
            if year != when.year:
                return "ended" if year < when.year else "upcoming"
            if self.category == "monthly" and self.data["month"] != when.month:
                return "recoverable" if self.data["month"] < when.month else "upcoming"
        status = self.data.get("status", "available")
        if "ends_on" in self.data and when > date.fromisoformat(self.data["ends_on"]):
            return "ended"
        if "starts_on" in self.data and when < date.fromisoformat(self.data["starts_on"]):
            return "upcoming"
        if status == "upcoming" and "starts_on" in self.data:
            return "available"
        return status

    def validate(self):
        d = self.data
        category = self.category
        check(
            isinstance(d, dict) and text(d.get("id")) and re.fullmatch(SLUG, self.id),
            "Expected a lowercase, hyphenated badge ID",
        )
        allowed = {"id", "original", "sources", "variants", "name"}
        if "name" in d:
            check(text(d["name"]), "Invalid badge name")
        if category in DATED or category == "submission-days":
            year = d.get("year")
            if category in DATED:
                allowed.add("year")
                check(type(year) is int and str(year) == self.directory.name, "Year does not match folder")
            field = "month" if category == "monthly" else "days"
            allowed.add(field)
            number = d.get(field)
            limit = 12 if field == "month" else 9999
            if category == "annual":
                limit = 366 if calendar.isleap(year) else 365
            check(type(number) is int and 1 <= number <= limit, f"Invalid {field}")
            expected = dated_id(category, year, number)
            check(self.id == expected, f"Expected ID {expected}")
        else:
            allowed.update(("status", "starts_on", "ends_on"))
            check(text(d.get("name")), "Missing name")
            check(d.get("status") in STATUSES, "Invalid or missing status")
            for field in ("starts_on", "ends_on"):
                if field in d:
                    check(
                        text(d[field]) and date.fromisoformat(d[field]).isoformat() == d[field],
                        f"Invalid {field}",
                    )
            check(d.get("starts_on", "") <= d.get("ends_on", "9999-12-31"), "Reversed availability dates")
            if category == "quests":
                allowed.add("quest")
                check(text(d.get("quest")), "Missing quest name")
            elif category == "study-plans":
                allowed.add("plan")
                check("plan" not in d or text(d["plan"]), "Invalid plan")
            elif category == "contests":
                allowed.update(("requirement", "rank"))
                check(
                    text(d.get("requirement")) and type(d.get("rank")) is int and d["rank"] > 0,
                    "Expected a contest requirement and positive sort rank",
                )
        check(not set(d) - allowed, f"Unknown fields: {sorted(set(d) - allowed)}")
        originals = d.get("original")
        check(
            isinstance(originals, dict) and "png" in originals and set(originals) <= {"png", "gif"},
            "Expected original PNG and optional GIF filenames",
        )
        for ext, filename in originals.items():
            original_name(filename, ext)
        sources = d.get("sources", {})
        check(isinstance(sources, dict) and sources.keys() <= originals.keys(), "Invalid source keys")
        for url in sources.values():
            check_url(url)
        check(isinstance(d.get("variants", []), list), "Variants must be a list")
        for v in d.get("variants", []):
            check(
                isinstance(v, dict)
                and text(v.get("label"))
                and text(v.get("file"))
                and re.fullmatch(self.id + "-" + SLUG + r"\.(png|gif)", v["file"]),
                "Invalid variant filename or label",
            )
            original_name(v.get("original"), Path(v["file"]).suffix[1:])
            check_url(v.get("source"))


def load_catalog(root=ROOT):
    badges = []
    for path in sorted((root / "badges").rglob("badges.json")):
        directory = path.parent.relative_to(root)
        parts = directory.parts
        check(len(parts) >= 2 and parts[1] in CATEGORIES, f"Unexpected catalog: {directory}")
        if parts[1] in DATED:
            check(len(parts) == 3 and re.fullmatch(r"[1-9][0-9]{3}", parts[2]), f"Expected year: {directory}")
        else:
            check(len(parts) == 2, f"Unexpected subdirectory: {directory}")
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
            check(isinstance(rows, list) and rows, "Expected a non-empty list")
            for index, row in enumerate(rows, 1):
                badge = Badge(directory, row)
                try:
                    badge.validate()
                except ValueError as exc:
                    raise ValueError(f"Record {index}: {exc}") from exc
                badges.append(badge)
        except ValueError as exc:
            raise ValueError(f"{directory}/badges.json: {exc}") from exc
    missing = set(CATEGORIES) - {b.category for b in badges}
    check(not missing, f"Missing collections: {sorted(missing)}")
    return badges


def image_digest(path):
    """Check image type, dimensions and end marker without decoding animations."""
    check(path.is_file() and not path.is_symlink(), f"Missing image or symbolic link: {path}")
    data = path.read_bytes()
    if path.suffix.lower() == ".png":
        valid = (
            len(data) >= 45
            and data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
            and all(struct.unpack(">II", data[16:24]))
            and data.endswith(b"IEND\xaeB\x60\x82")
        )
    else:
        valid = (
            path.suffix.lower() == ".gif"
            and len(data) >= 14
            and data[:6] in (b"GIF87a", b"GIF89a")
            and all(struct.unpack("<HH", data[6:10]))
            and data.rstrip(b"\x00").endswith(b";")
        )
    check(valid, f"Invalid or incomplete image: {path}")
    return hashlib.sha256(data).digest()


def validate_assets(badges, root=ROOT, incoming=None):
    """Use the pending source files during import, before changing the working tree."""
    incoming = incoming or {}
    expected = set()
    hashes = {}
    ids = set()
    for badge in badges:
        key = (badge.category, badge.id)
        check(key not in ids, f"Duplicate ID: {key}")
        ids.add(key)
        for path, _ in badge.assets():
            check(path not in expected, f"Duplicate path: {path}")
            expected.add(path)
            digest = image_digest(incoming.get(path, root / path))
            check(digest not in hashes, f"Duplicate artwork: {path} and {hashes.get(digest)}")
            hashes[digest] = path
    actual = {
        p.relative_to(root)
        for p in (root / "badges").rglob("*")
        if p.is_file() and p.name not in ("badges.json", "README.md", ".DS_Store")
    }
    check(not actual & incoming.keys(), "An import would overwrite existing artwork")
    check(not actual - expected, f"Unreferenced files: {sorted(actual - expected)}")
    check(expected == actual | incoming.keys(), "Asset filenames must match the catalog exactly")
