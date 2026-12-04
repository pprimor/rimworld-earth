"""Where a built preset lives: the shipped world in the mod's Worldbuilder/ folder, test regions in
the game's own presets folder."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RW = Path.home() / "Library/Application Support/RimWorld"


def find_preset(name):
    for d in (ROOT / "mod" / "Worldbuilder" / name, RW / "Worldbuilder" / name):
        if (d / "TerrainData.xml").exists(): return d
    raise SystemExit(f"no built preset named {name!r}")
