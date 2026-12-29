"""Import local artwork without renaming the source files or replacing existing badges."""
import argparse
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path

from catalog import ROOT, STATUSES, Badge, check, dated_id, load_catalog, today, validate_assets
from generate import render, write_pages


def images(directory):
    check(directory.is_dir(), f"Directory not found: {directory}")
    paths = sorted(p for p in directory.iterdir() if p.suffix.lower() in (".gif", ".png"))
    check(paths, f"No PNG or GIF files in {directory}")
    return paths


def group_months(paths, year, mapping):
    """Recognize 1, 01, 2026-01, 202601 and dcc-2026-1, or use an explicit map."""
    check(isinstance(mapping, dict), "Expected a JSON object mapping original filenames to month numbers")
    check(mapping.keys() <= {p.name for p in paths}, "Mapping contains unknown filenames")
    grouped = defaultdict(list)
    for path in paths:
        month = mapping.get(path.name)
        if month is None:
            match = re.fullmatch(rf"(?:(?:dcc-)?{year}-?)?(\d{{1,2}})", path.stem, re.I)
            check(match, f"Cannot infer month for {path.name}. Supply --mapping months.json")
            month = int(match[1])
        check(type(month) is int and 1 <= month <= 12, f"Invalid month for {path.name}")
        grouped[month].append(path)
    return grouped


def make_badge(directory, record, paths, sources):
    assets = {}
    for path in paths:
        ext = path.suffix.lower().lstrip(".")
        check(ext in ("png", "gif") and ext not in assets, f"Unexpected or duplicate file: {path}")
        assets[ext] = path
    check("png" in assets, f"Missing PNG for {record['id']}")
    record["original"] = {ext: assets[ext].name for ext in ("png", "gif") if ext in assets}
    if sources:
        record["sources"] = sources
    badge = Badge(directory, record)
    badge.validate()
    return badge, {directory / f"{badge.id}.{ext}": src for ext, src in assets.items()}


def plan_import(args):
    directory = Path("badges") / args.category
    if args.category in ("monthly", "annual"):
        check(1000 <= args.year <= 9999, "Use a four-digit year")
        directory /= str(args.year)
        paths = images(args.directory)
        if args.category == "monthly":
            mapping = json.loads(args.mapping.read_text(encoding="utf-8")) if args.mapping else {}
            for month, group in sorted(group_months(paths, args.year, mapping).items()):
                record = {"id": dated_id("monthly", args.year, month), "year": args.year, "month": month}
                yield make_badge(directory, record, group, {})
            return
        record = {"id": dated_id("annual", args.year, args.days), "year": args.year, "days": args.days}
    else:
        check(args.png.suffix.lower() == ".png", "Expected a PNG for --png")
        paths = [args.png]
        if args.gif:
            check(args.gif.suffix.lower() == ".gif", "Expected a GIF for --gif")
            paths.append(args.gif)
        if args.category == "submission-days":
            record = {"id": dated_id("submission-days", None, args.days), "days": args.days}
        else:
            slug = args.id or re.sub("[^a-z0-9]+", "-", args.name.lower()).strip("-")
            record = {"id": slug, "name": args.name, "status": args.status}
            for key in ("plan", "quest", "requirement", "rank", "starts_on", "ends_on"):
                if getattr(args, key, None) is not None:
                    record[key] = getattr(args, key)
    sources = {ext: url for ext, url in [("png", args.png_url), ("gif", args.gif_url)] if url}
    yield make_badge(directory, record, paths, sources)


def run(args, root=ROOT):
    catalog = load_catalog(root)
    pending = {}
    for badge, assets in plan_import(args):
        catalog.append(badge)
        pending.update(assets)
        print(f"  {badge.directory}/{badge.id}  ←  {', '.join(badge.data['original'].values())}")
    directory = badge.directory
    records = sorted((b.data for b in catalog if b.directory == directory), key=lambda d: d["id"])
    if args.category == "monthly":
        missing = sorted(set(range(1, 13)) - {r["month"] for r in records})
        if missing:
            print("Months still missing:", ", ".join(map(str, missing)))
    validate_assets(catalog, root, pending)
    pages = render(catalog, today(), root)
    if args.dry_run:
        print("Dry run complete. No files changed.")
        return
    (root / directory).mkdir(parents=True, exist_ok=True)
    path = root / directory / "badges.json"
    # Write metadata last so a failed copy never leaves a broken catalog.
    copied = []
    try:
        for target, src in pending.items():
            with src.open("rb") as source, (root / target).open("xb") as dest:
                copied.append(root / target)
                shutil.copyfileobj(source, dest)
        temporary = path.with_suffix(".json.tmp")
        with temporary.open("x", encoding="utf-8") as dest:
            copied.append(temporary)
            json.dump(records, dest, indent=2, ensure_ascii=False)
            dest.write("\n")
        temporary.replace(path)
    except OSError:
        for file in copied:
            file.unlink(missing_ok=True)
        raise
    write_pages(pages, root)


def parser_for_import():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command, category in [
        ("monthly", "monthly"),
        ("annual", "annual"),
        ("submission-days", "submission-days"),
        ("study-plan", "study-plans"),
        ("quest", "quests"),
        ("contest", "contests"),
    ]:
        sub = commands.add_parser(command)
        sub.set_defaults(category=category)
        sub.add_argument("--dry-run", action="store_true", help="Validate without writing files")
        if category in ("monthly", "annual"):
            sub.add_argument("year", type=int)
            if category == "annual":
                sub.add_argument("days", type=int)
            sub.add_argument("directory", type=Path)
        else:
            if category == "submission-days":
                sub.add_argument("days", type=int)
            else:
                sub.add_argument("--name", required=True)
                sub.add_argument("--id", help="Override the filename stem derived from the name")
                sub.add_argument("--status", choices=STATUSES, default="available")
                sub.add_argument("--starts-on", help="First day, YYYY-MM-DD (UTC)")
                sub.add_argument("--ends-on", help="Last day, YYYY-MM-DD (UTC)")
                if category == "study-plans":
                    sub.add_argument("--plan", help="Study plan title if different from the badge name")
                if category == "quests":
                    sub.add_argument("--quest", required=True, help="Quest title")
                if category == "contests":
                    sub.add_argument("--requirement", required=True)
                    sub.add_argument("--rank", type=int, required=True, help="Display order (lowest first)")
            sub.add_argument("--png", type=Path, required=True)
            sub.add_argument("--gif", type=Path)
        if category == "monthly":
            sub.add_argument("--mapping", type=Path, help="JSON mapping original filenames to month numbers")
        else:
            sub.add_argument("--png-url")
            sub.add_argument("--gif-url")
    return parser


if __name__ == "__main__":
    parser = parser_for_import()
    try:
        run(parser.parse_args())
    except (ValueError, OSError) as error:
        parser.error(str(error))
