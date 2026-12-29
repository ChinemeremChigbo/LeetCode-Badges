"""Build small WebP copies of the catalog PNGs for the main README."""
import shutil
import struct
import subprocess

from catalog import ROOT, load_catalog, validate_assets


def build(badges, root=ROOT):
    if not shutil.which("cwebp"):
        raise SystemExit("Install the webp package to build thumbnails (cwebp).")
    for badge in badges:
        source = root / badge.png
        dest = root / badge.thumbnail
        # Render at twice the table width for high-density screens. Never enlarge a small original.
        with source.open("rb") as image:
            image.seek(16)
            width = min(156, struct.unpack(">I", image.read(4))[0])
        data = subprocess.check_output(
            ["cwebp", "-quiet", "-q", "92", "-resize", str(width), "0", str(source), "-o", "-"]
        )
        if not dest.exists() or dest.read_bytes() != data:
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(data)


if __name__ == "__main__":
    catalog = load_catalog()
    validate_assets(catalog)
    build(catalog)
    print(f"Built thumbnails for {len(catalog)} badges.")
