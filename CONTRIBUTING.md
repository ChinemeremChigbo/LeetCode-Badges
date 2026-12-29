# Contributing to LeetCode Badges

This community archive covers LeetCode.com. To suggest a badge or correct an entry, [open a report](https://github.com/ChinemeremChigbo/LeetCode-Badges/issues/new/choose). Include the badge name, how to earn it, a public source or screenshot, and any known availability dates. Please remove personal information.

## Add artwork

Use Python 3.10 or newer from the repository root. The scripts use the standard library. Put original files you can share in the ignored `incoming/` directory. The importer copies the files, records their original names and regenerates the galleries. It leaves the input files alone.

### Monthly challenges

Use one directory per year. Each month needs a PNG and can also have a GIF. You can add a few months at a time. The importer reports missing months.

```sh
python3 scripts/import_badges.py monthly 2027 incoming/ --dry-run
python3 scripts/import_badges.py monthly 2027 incoming/
```

The importer understands names like `1.png`, `01.gif`, `202701.gif`, `2027-01.png` and `dcc-2027-1.png`. For unfamiliar names, put an explicit mapping in `incoming/months.json`. Map each filename to a number from 1 through 12.

```json
{
  "January_large.png": 1,
  "January_animated.gif": 1
}
```

```sh
python3 scripts/import_badges.py monthly 2027 incoming/ --mapping incoming/months.json
```

### Other collections

For an annual milestone, use a directory containing only that badge’s PNG and optional GIF. For other collections, specify the files individually. These commands illustrate the input format. Only add confirmed badges that are missing from the archive.

```sh
python3 scripts/import_badges.py annual 2027 100 incoming/
python3 scripts/import_badges.py submission-days 2500 --png incoming/milestone.png
python3 scripts/import_badges.py study-plan --name "Example Plan" --png incoming/plan.png --gif incoming/plan.gif
python3 scripts/import_badges.py quest --name "Example Badge" --quest "Example Quest" --png incoming/quest.png --starts-on 2027-02-01 --ends-on 2027-02-28
python3 scripts/import_badges.py contest --name "Example Rank" --rank 3 --requirement "Meet the published rating requirement" --png incoming/rank.png
```

All import commands support `--dry-run`. See `python3 scripts/import_badges.py quest --help` for an example of the available options. For single badges, use `--png-url` and `--gif-url` to record public download URLs. The scripts never fetch these URLs. Avoid URLs containing private tokens.

## Update an existing badge

Edit the relevant `badges.json` and run the generator. The importer rejects duplicate IDs, duplicate artwork and conflicting filenames to protect existing entries.

- Keep each badge’s ID stable. Use lowercase letters, digits and single hyphens. Give the PNG and optional GIF the same stem as the ID. Monthly IDs follow `2026-01`, annual IDs follow `2026-050-days`, and lifetime IDs follow `0365-days`.
- Keep the exact original filenames in `original`. Record known public download URLs in an optional `sources` object with `png` and `gif` keys. Omit unknown sources.
- To add a GIF later, copy it next to the PNG and add its original filename under `original.gif`. To preserve another design, add a `variants` entry with a `file` named after the badge plus a suffix, an `original` filename, a short `label` and an optional `source`. See [LeetCode 75](badges/study-plans/badges.json).
- Study plans, quests and contest rankings use `available`, `upcoming`, `recoverable`, `ended`, `retired` or `unverified`. For known availability windows, use `available` with optional inclusive `starts_on` and `ends_on` dates in UTC. Contest `rank` controls display order, lowest first.
- Monthly and annual availability follows the UTC calendar. Earlier months in the same year may be recoverable with [Time Travel Tickets](https://support.leetcode.com/hc/en-us/articles/14677342930835-What-Are-Time-Travel-Tickets). Actual eligibility depends on a user’s history.

## Verify a contribution

```sh
python3 scripts/generate.py
python3 scripts/validate.py
python3 -m unittest discover -s tests -v
python3 scripts/check_missing.py
```

Review the artwork and the generated pages. Include the metadata, images and changed READMEs in the same pull request. Edit the templates in `scripts/generate.py` for layout changes. Generated READMEs will be overwritten.

The main README shows a clickable index of available badges and a row for every badge, including archived ones. Links to individual rows use the category and ID so they keep working when a badge leaves the index. The category galleries retain the full PNG and GIF links.

New badges use the original PNG until GitHub Actions builds a smaller WebP preview. To refresh previews locally, install `cwebp` (the `webp` package), run `python3 scripts/thumbnails.py`, then run the generator. The original images stay untouched. This step is optional for contributors.

Generation, validation and reminder checks accept `--date YYYY-MM-DD` to simulate a rollover. Run the generator again without that option to restore today’s pages.

## Repository automation

- Pull requests run the tests and validate metadata, image names, file signatures, duplicate files, internal links and generated pages.
- On changes to the catalog or scripts on `main`, the generator refreshes the thumbnails and READMEs. The daily run at 00:17 UTC updates the READMEs only. The workflow commits changed files and needs permission to push to `main`. It never force-pushes.
- Daily at 06:43 UTC, the reminder workflow checks for missing months, next year’s artwork in December, historical milestones at 50, 100, 200 and 300 days, and unverified entries. It opens review issues for new gaps. A reminder is a prompt to check the facts. It does not add a badge. Keep the hidden issue marker when editing a reminder so closing it prevents repeat reports.
- Running `check_missing.py` locally only prints findings. The workflow uses `--create-issues` with the GitHub CLI, `GITHUB_REPOSITORY` and the workflow token. No LeetCode credentials are needed.

All three workflows can also be run manually from GitHub Actions.
