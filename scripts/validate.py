"""Check catalog records, image files, internal links and generated Markdown."""
import argparse
import re
from datetime import date

from catalog import ROOT, check, load_catalog, today, validate_assets
from generate import render


def validate_pages(pages, root=ROOT):
    stale = []
    for path, content in pages.items():
        dest = root / path
        if not dest.is_file() or dest.read_text(encoding="utf-8") != content:
            stale.append(str(path))
        anchors = re.findall(r'<a name="([^"]+)">', content)
        check(len(anchors) == len(set(anchors)), f"Duplicate anchor in {path}")
        targets = set(anchors)
        for heading in re.findall(r"^#{1,6} (.+)$", content, re.MULTILINE):
            targets.add(re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-"))
        for link in re.findall(r'(?:href="|src="|\]\()([^")]+)', content):
            if link.startswith(("https://", "http://")):
                continue
            if link.startswith("#"):
                check(link[1:] in targets, f"Broken jump link in {path}: {link}")
                continue
            target = (dest.parent / link).resolve()
            check(
                target.is_relative_to(root.resolve()) and target.is_file(), f"Broken link in {path}: {link}"
            )
    extra = {p.relative_to(root) for p in (root / "badges").rglob("README.md")} - pages.keys()
    check(not extra, f"Unexpected gallery pages: {sorted(extra)}")
    check(not stale, f"Run python3 scripts/generate.py to update: {', '.join(stale)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, default=today(), help="UTC date (YYYY-MM-DD)")
    args = parser.parse_args()
    try:
        badges = load_catalog()
        validate_assets(badges)
        pages = render(badges, args.date)
        validate_pages(pages)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    count = sum(len(list(b.assets())) for b in badges)
    print(f"Valid: {len(badges)} badges, {count} images, {len(pages)} pages ({args.date} UTC).")


if __name__ == "__main__":
    main()
