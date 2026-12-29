"""Report gaps for human review. Only --create-issues contacts GitHub."""
import argparse
import os
import subprocess
from datetime import date

from catalog import load_catalog, today, validate_assets


def reminders(badges, when):
    year = when.year
    # The next year's art may be available before January. Never use it early.
    for target in [year, year + 1] if when.month == 12 else [year]:
        months = {b.data["month"] for b in badges if b.category == "monthly" and b.data["year"] == target}
        missing = sorted(set(range(1, 13)) - months)
        if missing:
            yield (
                f"monthly-{target}",
                f"Check {target} monthly challenge artwork",
                f"Months missing from the catalog: {', '.join(map(str, missing))}. "
                "Check which designs have been released. Import confirmed artwork as it becomes available.",
            )
    annual = {b.data["days"] for b in badges if b.category == "annual" and b.data["year"] == year}
    for days in (50, 100, 200, 300):
        if when.timetuple().tm_yday >= days and days not in annual:
            yield (
                f"annual-{year}-{days}",
                f"Verify the {year} milestone for {days} days",
                f"The catalog has no {days}-day badge for {year}. This milestone appeared in past years. "
                "Confirm whether LeetCode issued it this year before adding it.",
            )
    for b in badges:
        if b.status(when) == "unverified":
            yield (
                f"review-{b.category}-{b.id}",
                f"Verify {b.category}/{b.id}",
                f"Check the requirements and availability of {b.id} in the {b.category} collection.",
            )


def create_issues(items):
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        raise ValueError("Set GITHUB_REPOSITORY to the intended owner/repository")
    # Include closed issues so a dismissed or resolved reminder stays closed.
    existing = subprocess.check_output(
        [
            "gh",
            "api",
            "--paginate",
            f"repos/{repo}/issues?state=all&per_page=100",
            "--jq",
            '.[] | select(has("pull_request") | not) | .body // ""',
        ],
        text=True,
    )
    for key, title, body in items:
        marker = f"<!-- badge-check:{key} -->"
        if marker not in existing:
            subprocess.run(
                [
                    "gh",
                    "issue",
                    "create",
                    "--repo",
                    repo,
                    "--title",
                    title,
                    "--body",
                    f"{body}\n\nSee [CONTRIBUTING.md](https://github.com/{repo}/blob/main/CONTRIBUTING.md).\n\n{marker}",
                ],
                check=True,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, default=today(), help="UTC date (YYYY-MM-DD)")
    parser.add_argument(
        "--create-issues", action="store_true", help="Post new reminders to GITHUB_REPOSITORY"
    )
    args = parser.parse_args()
    try:
        badges = load_catalog()
        validate_assets(badges)
        items = list(reminders(badges, args.date))
    except (ValueError, OSError) as error:
        # Keep a broken archive visible even when generation has to stop.
        if args.create_issues:
            create_issues(
                [
                    (
                        "invalid-catalog",
                        "Check badge metadata and artwork",
                        "The catalog validation failed. See the latest Check missing badges workflow run for details.",
                    )
                ]
            )
        parser.error(str(error))
    for _, title, body in items:
        print(f"{title}\n{body}\n")
    if items and args.create_issues:
        create_issues(items)


if __name__ == "__main__":
    main()
