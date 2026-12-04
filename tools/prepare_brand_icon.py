"""Convert the user-supplied PNG to a multi-size Windows icon without redraw."""

from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = ROOT / "app/ui/mihome-logo.png"
    destination = source.with_suffix(".ico")
    with Image.open(source) as image:
        image.convert("RGBA").save(destination, format="ICO",
            sizes=[(size, size) for size in (16, 24, 32, 48, 64, 128, 256)])
    print(f"Prepared {destination.relative_to(ROOT)} from the supplied PNG")


if __name__ == "__main__":
    main()
