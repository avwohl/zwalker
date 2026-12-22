#!/usr/bin/env python3
"""Index published binaries and source targets. Registration does not imply a win."""
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from scripts.test_zorkie_game import GAMES, ZORKIE  # noqa: E402
from zwalker.replay import story_id  # noqa: E402

ZIL_SRC = ZORKIE / "tests" / "test-games" / "infocom-zil"
ZCODE = REPO / "games" / "zcode"
WT = REPO / "walkthroughs"

_VMAP = {"ZIP": 3, "EZIP": 4, "XZIP": 5, "YZIP": 6}

# Games that COMPILE + BOOT from source but have no verified win yet (no
# locally-distributable published binary to derive a route from). Phase-1
# outcome; these are route-derivation candidates for the binary/solve track.
# value = (correct entry relative to the source dir, extra compile flags, version)
SRC_BOOTS = {
    "seastalker": ("seastalker.zil", ["--allow-undefined-routines"], 3),
    "bureaucracy": ("b.zil", ["--allow-undefined-routines"], 4),
    "minizork2": ("MULTI:macros,syntax,dungeon,clock,main,parser,demons,crufty,"
                  "verbs,actions,fights,melee", ["--allow-undefined-routines"], 3),
    "sampler": ("sampler.zil", ["--allow-undefined-routines"], 3),
    "nordandbert": ("nordandbert.zil", [], 4),  # the-infocom-files mirror
    "borderzone": ("spy.zil", [], 5),  # first V5 game: compiles/boots/parses
}


def src_version(game_dir: Path):
    """Z-version of a ZIL source tree: <VERSION ...> directive, else a COMPILED .z."""
    for zil in game_dir.glob("*.zil"):
        m = re.search(r"<VERSION\s+(ZIP|EZIP|XZIP|YZIP|[1-8])\b",
                      zil.read_text(errors="ignore"), re.I)
        if m:
            tok = m.group(1).upper()
            return _VMAP.get(tok, int(tok) if tok.isdigit() else None)
    # fall back to any compiled .z<N> in the tree
    for z in list(game_dir.rglob("*.z[1-8]")):
        return int(z.suffix[-1])
    return None


# Exact aliases only. Different releases and formats need separate rows.
ALIASES = {
    "hhgg": "hitchhikersguide", "lgop": "leathergoddesses",
    "hollywood": "hollywoodhijinx", "plundered": "plunderedhearts",
    "lurking": "lurkinghorror", "zork_iii": "zork3",
}
SOURCE_NAMES = {"minizork-1987": "minizork", "minizork-1982": "minizork2",
                "infocom-sampler": "sampler"}
# The submodule directory can be empty on a fresh checkout.
UNREGISTERED = {"abyss": 6, "arthur": 6, "beyondzork": 5, "checkpoint": 5,
                "journey": 6, "restaurant": 6, "sherlock": 5, "zorkzero": 6}


def published_routes(path):
    # A file with the same stem can contain a completely different story.
    if path.stem == "advent" and path.suffix != ".z3":
        return []
    stem = "zork3" if path.stem == "zork_iii" else path.stem
    pattern = re.compile(re.escape(stem) + r"_verified_(?:win|[0-9]+)\.txt")
    return sorted(w.name for w in WT.glob("*.txt") if pattern.fullmatch(w.name))


def build():
    rows = {}

    def row(name):
        return rows.setdefault(name, {"game": name, "src_kind": None, "src_dir": None,
                                      "src_version": None, "pub_walkthroughs": [],
                                      "src_walkthroughs": []})

    dirs = {p.name for p in ZIL_SRC.glob("*") if p.is_dir() and p.name != "zilf"}
    dirs.update(UNREGISTERED)
    dirs.update(SOURCE_NAMES)
    dirs.update(set(SRC_BOOTS) - set(SOURCE_NAMES.values()))
    for dirname in sorted(dirs):
        name = SOURCE_NAMES.get(dirname, dirname)
        if name in GAMES:
            continue
        r = row(name)
        r.update(src_kind="zil", src_dir=dirname,
                 src_version=UNREGISTERED.get(name) or src_version(ZIL_SRC / dirname),
                 src_entry=None, src_frontier=False)
        if name in SRC_BOOTS:
            entry, flags, version = SRC_BOOTS[name]
            r.update(src_boots=True, src_entry=entry, src_compile_flags=flags, src_version=version)

    for name, spec in GAMES.items():
        r = row(name)
        zil = spec["zil"]
        folder = zil.parent.name if zil.parent.parent == ZIL_SRC else None
        r.update(src_kind="zil" if folder else "zilf/toy", src_dir=folder,
                 src_version=spec["version"], src_entry=zil.name,
                 src_frontier=spec.get("frontier", False),
                 src_walkthroughs=[spec["walkthrough"].name])

    for path in sorted(ZCODE.glob("*.z[1-8]")):
        data = path.read_bytes()
        if len(data) < 64 or data[0] != int(path.suffix[-1]):
            print(f"Skipped invalid header in {path.name}", file=sys.stderr)
            continue
        name = ALIASES.get(path.stem, path.stem)
        if "pub_path" in rows.get(name, {}):
            name = path.name
        r = row(name)
        r.update(pub_path=str(path.relative_to(REPO)), pub_version=data[0])
        routes = published_routes(path)
        if routes:
            r.update(pub_walkthroughs=routes, pub_sha256=story_id(data))
    return {"generated_by": "scripts/build_manifest.py",
            "games": [rows[k] for k in sorted(rows)]}


if __name__ == "__main__":
    manifest = build()
    (REPO / "corpus_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Wrote {len(manifest['games'])} games to corpus_manifest.json")
