#!/usr/bin/env python3
"""Get Z-machine games from the IF Archive and check each distinct story."""
import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import quote, unquote, urlsplit

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
CACHE = REPO / "games" / "ifarchive"
MIRROR = CACHE / "mirror"
ROUTES = REPO / "walkthroughs" / "ifarchive"
HOST = "ifarchive.org"
STORIES = re.compile(r"\.(z[1-8]|zblorb|zlb|blorb)$", re.I)
HEADERS = {"User-Agent": "zwalker-corpus-fetch/1.0 (Z-machine interpreter testing)"}


def archive_files(text):
    folder = None
    for line in text.splitlines():
        if line.startswith("if-archive/") and line.endswith(":"):
            folder = line[len("if-archive/"):-1]
        elif folder and line.startswith("-"):
            parts = line.split(None, 8)
            if len(parts) != 9 or not parts[4].isdigit():
                continue
            name = folder + "/" + parts[8]
            if ".." not in name.split("/") and not name.startswith("/"):
                yield name, int(parts[4])


def listed_files(text, packages=()):
    for name, size in archive_files(text):
        if not name.startswith(("games/", "art/", "infocom/demos/")):
            continue
        if name.startswith("games/adrift/"):
            continue
        if STORIES.search(name) or (name.lower().endswith(".zip") and
                (name in packages or ("/zcode/" in name and not name.lower().endswith("_feelies.zip")))):
            yield name, size


def ifdb_links(path, urls=None, records=None):
    """Read the download links from an IFDB export without executing SQL."""
    from zipfile import ZipFile
    packages = set()
    titles = set()
    links = 0
    with ZipFile(path) as archive, archive.open("ifdb-archive.sql") as f:
        active = False
        for line in f:
            if line.startswith(b"INSERT INTO "):
                active = line.startswith(b"INSERT INTO `gamelinks` VALUES")
                if records is not None and line.startswith(b"INSERT INTO `games` VALUES"):
                    active = "games"
                if records is not None and line.startswith(b"INSERT INTO `ifids` VALUES"):
                    active = "ifids"
            if not active or not line.startswith(b"("):
                continue
            raw = line.decode("utf-8", "replace").rstrip()[1:-2]
            fields = next(csv.reader([raw], quotechar="'", escapechar="\\"))
            if active in ("games", "ifids"):
                if active == "games":
                    records[fields[0]]["title"] = fields[1]
                else:
                    records[fields[2]]["ifids"].add(fields[1].upper())
                if line.endswith(b";\n"):
                    active = False
                continue
            if len(fields) != 12:
                raise ValueError("Unexpected IFDB gamelinks schema")
            if fields[6] in ("6", "13"):  # Z-Code and Z-Code/Blorb
                links += 1
                titles.add(fields[1])
                if records is not None:
                    records[fields[1]]["links"].add((fields[4].strip(), fields[10]))
                if urls is not None:
                    urls.add(fields[4].strip())
                url = urlsplit(fields[4])
                if (url.hostname in (HOST, "www." + HOST, "mirror." + HOST)
                        and url.path.startswith("/if-archive/")):
                    packages.add(unquote(url.path[len("/if-archive/"):]))
            if line.endswith(b";\n"):
                active = False
    if not links:
        raise ValueError("No Z-code links in IFDB export")
    print(f"{len(titles)} IFDB entries with {links} Z-code links")
    return packages


class Downloads:
    """Keep connections open. Limit the request rate across all workers."""

    def __init__(self):
        self.lock = threading.Lock()
        self.local = threading.local()
        self.next_start = 0

    def get(self, path, size=None, root=MIRROR):
        target = root / path
        if size and target.is_file() and target.stat().st_size == size:
            return "cached"
        for attempt in range(3):
            with self.lock:
                time.sleep(max(0, self.next_start - time.monotonic()))
                self.next_start = time.monotonic() + 0.20
            if not hasattr(self.local, "conn"):
                self.local.conn = http.client.HTTPSConnection(HOST, timeout=30)
            conn = self.local.conn
            try:
                conn.request("GET", "/if-archive/" + quote(path), headers=HEADERS)
                response = conn.getresponse()
                if response.status in (301, 302, 307, 308):
                    host = "ukrestrict.ifarchive.org"
                    url = "/if-archive/" + quote(path)
                    if response.getheader("Location") != f"https://{host}{url}":
                        raise ValueError("Unexpected redirect")
                    response.read()
                    if not hasattr(self.local, "mirror"):
                        self.local.mirror = http.client.HTTPSConnection(host, timeout=30)
                    conn = self.local.mirror
                    conn.request("GET", url, headers=HEADERS)
                    response = conn.getresponse()
                if response.status == 429:
                    with self.lock:
                        self.next_start = time.monotonic() + 30
                if response.status != 200:
                    raise ValueError(f"HTTP {response.status}")
                data = response.read((size or 16 * 1024**2) + 1)
                if size and len(data) != size:
                    raise ValueError(f"Expected {size} bytes, got {len(data)}")
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_suffix(target.suffix + ".part")
                tmp.write_bytes(data)
                tmp.replace(target)
                return "downloaded"
            except (OSError, http.client.HTTPException, ValueError) as exc:
                conn.close()
                if attempt == 2:
                    return str(exc)
                time.sleep(2 ** attempt)


def guide_files(text):
    """Select plain guides and command transcripts for this collection."""
    for path, size in archive_files(text):
        if size > 256000:
            continue
        if path.startswith("solutions/") and path.lower().endswith((".sol", ".txt", ".rec", ".cmd", ".walk")):
            yield path, size
        elif (path.startswith("games/") and ("/zcode/" in path or "/inform/" in path)
              and re.search(r"(walk[^/]*[.]txt|sol[^/]*[.]txt|[.](rec|cmd|sol))$", path, re.I)):
            yield path, size


def fetch(all_guides=False):
    fetcher = Downloads()
    status = fetcher.get("ls-lR")
    if status != "downloaded":
        raise RuntimeError(status)
    text = (MIRROR / "ls-lR").read_text(errors="replace")
    export, size = max((path, size) for path, size in archive_files(text)
                       if re.fullmatch(r"info/ifdb/ifdb-archive-[0-9]{8}\.zip", path))
    status = fetcher.get(export, size, CACHE)
    if status not in ("cached", "downloaded"):
        raise RuntimeError(status)
    files = dict(listed_files(text, ifdb_links(CACHE / export)))
    registry = json.loads((ROUTES / "verified.json").read_text())
    guides = {spec["guide"] for spec in registry.values()
              if "guide" in spec and "!" not in spec["guide"]}
    if all_guides:
        guides.update(dict(guide_files(text)))
    sizes = dict(archive_files(text))
    names = {route.stem for route in ROUTES.glob("*.txt")}

    def priority(path):
        key = path[6:].replace("/zcode/", "/").replace("/", "__").rsplit(".", 1)[0]
        return key not in names and path != "games/zcode/Mansion.zip", "/old/" in path, files[path], path
    paths = sorted(files, key=priority)
    print(f"IF Archive lists {len(paths)} candidate files", flush=True)
    counts = Counter()
    failures = {}
    with ThreadPoolExecutor(3) as pool:
        for i, (path, state) in enumerate(zip(paths, pool.map(lambda p: fetcher.get(p, files[p]), paths)), 1):
            counts[state] += 1
            if state not in ("cached", "downloaded"):
                failures[path] = state
                print(f"{path} {state}", flush=True)
            if i % 100 == 0:
                print(i, dict(counts), flush=True)
    for guide in sorted(guides):
        if guide not in sizes:
            failures[guide] = "Missing from archive index"
            continue
        state = fetcher.get(guide, sizes[guide], CACHE / "guides")
        if state not in ("cached", "downloaded"):
            failures[guide] = state
    (CACHE / "download_errors.json").write_text(json.dumps(failures, indent=2) + "\n")
    print(dict(counts))
    return int(bool(failures))


def zcode(blob):
    """Read the executable chunk of a Blorb, or a plain story."""
    if blob[:4] == b"FORM" and blob[8:12] == b"IFRS":
        end = int.from_bytes(blob[4:8], "big") + 8
        if end > len(blob):
            return None
        offset = 12
        while offset + 8 <= end:
            tag = blob[offset:offset+4]
            size = int.from_bytes(blob[offset+4:offset+8], "big")
            offset += 8
            if offset + size > end:
                return None
            if tag == b"ZCOD":
                blob = blob[offset:offset+size]
                break
            offset += size + (size & 1)
        else:
            return None
    if len(blob) < 64 or blob[0] not in range(1, 9):
        return None
    if not 64 <= int.from_bytes(blob[14:16], "big") <= len(blob):
        return None
    return blob


def zip_stories(archive, prefix="", depth=0):
    from io import BytesIO
    from zipfile import BadZipFile, ZipFile
    budget = 64 * 1024**2
    for member in archive.infolist():
        name = member.filename
        if member.is_dir() or name.startswith("__MACOSX/"):
            continue
        nested = not depth and name.lower().endswith(".zip")
        if not (STORIES.search(name) or nested):
            continue
        if nested and member.file_size > 32 * 1024**2:
            continue
        if member.file_size > budget:
            raise ValueError("Story members exceed 64 MiB")
        budget -= member.file_size
        if nested:
            try:
                with ZipFile(BytesIO(archive.read(member))) as inner:
                    yield from zip_stories(inner, name + "!", depth + 1)
            except BadZipFile:
                continue
        else:
            try:
                content = archive.read(member)
            except NotImplementedError:
                # Some early ZIP files use Implode, unsupported by zipfile.
                # Read one bounded member to stdout without extracting any paths.
                import subprocess
                from tempfile import TemporaryDirectory
                if member.compress_type != 6 or not re.fullmatch(r"[a-zA-Z0-9_.]+", name):
                    raise
                with TemporaryDirectory() as temp:
                    path = Path(temp) / "legacy.zip"
                    if archive.filename:
                        path = Path(archive.filename)
                    else:
                        path.write_bytes(archive.fp.getvalue())
                    with subprocess.Popen(["unzip", "-p", str(path), name],
                                          stdout=subprocess.PIPE) as child:
                        content = child.stdout.read(member.file_size + 1)
                        if len(content) != member.file_size:
                            child.kill()
                            raise ValueError("Incorrect member size")
                        if child.wait(timeout=10):
                            raise ValueError("Failed to read legacy ZIP")
            data = zcode(content)
            if data:
                yield prefix + name, data


def unpack(path):
    """Read only story members. Never extract member paths from a ZIP."""
    from zipfile import ZipFile
    with path.open("rb") as f:
        signature = f.read(4)
    if signature.startswith(b"PK"):
        with ZipFile(path) as archive:
            yield from zip_stories(archive)
    elif path.stat().st_size <= 64 * 1024**2:
        data = zcode(path.read_bytes())
        if data:
            yield "", data


def story_ifid(data):
    """Identify a catalog entry using the Treaty of Babel Z-code rules."""
    serial = data[18:24]
    if not re.match(rb"[89]|0[0-5]", serial):
        marker = re.search(rb"UUID://([A-Za-z0-9-]{1,64})//", data)
        if marker:
            return marker[1].decode("ascii").upper()
    serial = re.sub(rb"[^A-Za-z0-9]", b"-", serial).decode("ascii").upper()
    ifid = f"ZCODE-{int.from_bytes(data[2:4], 'big')}-{serial}"
    if serial[0].isdigit() and serial[0] != "8" and serial != "000000":
        ifid += "-" + data[28:30].hex().upper()
    return ifid


def inventory():
    """Index by the exact story bytes. Keep every release and download path."""
    from zipfile import BadZipFile
    story_dir = CACHE / "stories"
    story_dir.mkdir(parents=True, exist_ok=True)
    stories = {}
    skipped = {}
    directories = [
        ("local", REPO / "games" / "zcode", "*"),
        ("archive", MIRROR, "**/*"),
        ("ifdb", CACHE / "ifdb", "**/*"),
        ("historical", REPO.parent / "zorkie/tests/test-games/infocom-zil", "*/COMPILED/*"),
    ]
    for kind, folder, pattern in directories:
        for path in sorted(folder.glob(pattern)):
            if not path.is_file() or not (STORIES.search(path.name) or path.suffix.lower() == ".zip"):
                continue
            rel = path.relative_to(folder).as_posix()
            source = f"{kind}/{rel}"
            found = False
            try:
                for member, data in unpack(path):
                    found = True
                    digest = hashlib.sha256(data).hexdigest()
                    name = f"{digest}.z{data[0]}"
                    story = story_dir / name
                    if not story.is_file() or story.read_bytes() != data:
                        story.write_bytes(data)
                    row = stories.setdefault(digest, {
                        "version": data[0], "release": int.from_bytes(data[2:4], "big"),
                        "serial": data[18:24].decode("ascii", "replace"),
                        "ifid": story_ifid(data), "sources": [],
                    })
                    row["sources"].append(source + ("!" + member if member else ""))
                    if re.fullmatch(r"(czech|gntests|etude)\.z[1-8]", path.name, re.I):
                        row["test"] = True
                if not found:
                    skipped[source] = "No Z-machine story found"
            except (BadZipFile, ValueError, RuntimeError, OSError) as exc:
                skipped[source] = str(exc)
    (CACHE / "stories.json").write_text(json.dumps(stories, indent=2) + "\n")
    (CACHE / "skipped.json").write_text(json.dumps(skipped, indent=2) + "\n")
    for kind, _, _ in directories:
        print(kind, sum(any(s.startswith(kind + "/") for s in row["sources"])
                        for row in stories.values()), "distinct files")
    print(len(stories), "distinct story files including tests")
    print("Versions", dict(sorted(Counter(r["version"] for r in stories.values()).items())))
    print(len(skipped), "containers without a readable story")
    return stories


def story_path(digest, row):
    return CACHE / "stories" / f"{digest}.z{row['version']}"


def _timeout(*_):
    raise TimeoutError("Per-story time limit")


def exercise(job):
    import signal
    from zwalker.replay import boot, command, save_solution
    from zwalker.search import search
    digest, row, attempts, seconds, output = job
    result = {"boot": False, "commands": 0}
    if row.get("test") or row["version"] in (6, 7):
        return {**result, "status": "test" if row.get("test") else "unsupported"}
    file = story_path(digest, row)
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, _timeout)
        signal.alarm(seconds)
    try:
        data = file.read_bytes()
        vm, banner = boot(data, 1)
        result.update(boot=True, title=banner[:240].strip())
        for cmd in ("look", "inventory"):
            if vm.finished:
                break
            command(vm, cmd)
            result["commands"] += 1
        result["status"] = "stopped" if vm.finished else "prompt"
        if attempts:
            result["search"] = "started"
            run = search(data, max_attempts=attempts)
            result.update(search="limit" if not run.solution else "candidate",
                          attempts=run.attempts, faults=run.faults)
            if run.solution:
                save_solution(output / "candidates" / f"{digest}.json", file, run.solution)
    except Exception as exc:
        if result.get("search") == "started":
            result["search"] = "incomplete"
        else:
            result["status"] = "error"
        result["error"] = f"{type(exc).__name__} {exc}"[:250]
    finally:
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)
    return result


def check(stories, output, workers, attempts, seconds, resume):
    from concurrent.futures import ProcessPoolExecutor, as_completed
    directory = output / "results"
    directory.mkdir(parents=True, exist_ok=True)
    jobs = []
    results = {}
    for digest, row in stories.items():
        dest = directory / f"{digest}.json"
        if resume and dest.exists():
            saved = json.loads(dest.read_text())
            if saved.get("budget", 0) >= attempts:
                results[digest] = saved
                continue
        jobs.append((digest, row, attempts, seconds, output))
    print(f"Testing {len(jobs)} distinct files. Reusing {len(results)} results.", flush=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(exercise, job): job[0] for job in jobs}
        for i, f in enumerate(as_completed(futures), 1):
            digest = futures[f]
            result = f.result()
            result["budget"] = attempts
            (directory / f"{digest}.json").write_text(json.dumps(result, indent=2) + "\n")
            results[digest] = result
            if i % 100 == 0:
                print(i, "complete", flush=True)
    print("Smoke tests", dict(Counter(r["status"] for r in results.values())))
    if attempts:
        print("Search", dict(Counter(r["search"] for r in results.values() if "search" in r)))
    return results


def cross_check(stories, output, workers):
    """Run a fixed input stream under dfrotz. A banner only suggests a route."""
    import shutil
    import subprocess
    from tempfile import TemporaryDirectory
    from zwalker.search import VICTORY

    interpreter = shutil.which("dfrotz")
    if not interpreter:
        raise FileNotFoundError("Put dfrotz on PATH for the independent check")
    commands = ["look", "inventory", "wait", "north", "east", "examine me", "score",
                "yes", "y", "take all", "west", "south", "jump", "open door", "up",
                "down", "in", "out", "wait", "wait", "wait", "quit", "y"]
    inputs = ("\n".join(commands) + "\n").encode()
    output.mkdir(parents=True, exist_ok=True)

    def test(pair):
        digest, row = pair
        if row.get("test"):
            return "test"
        with TemporaryDirectory() as directory:
            args = [interpreter, "-R", directory, "-s", "1", "-m", "-h", "300",
                    "-w", "180", "-p", "-q", str(story_path(digest, row))]
            with (Path(directory) / "transcript").open("w+b") as log:
                try:
                    proc = subprocess.run(args, input=inputs, stdout=log, stderr=subprocess.STDOUT,
                                          timeout=5, cwd=directory)
                except subprocess.TimeoutExpired:
                    return "timeout"
                if proc.returncode:
                    return f"exit {proc.returncode}"
                log.seek(0)
                text = log.read(256 * 1024).decode("ascii", "replace")
                if re.search(VICTORY, text):
                    return "banner"
                return "exit 0"

    with ThreadPoolExecutor(workers) as pool:
        states = dict(zip(stories, pool.map(test, stories.items())))
    (output / "dfrotz.json").write_text(json.dumps({"commands": commands, "results": states},
                                                    indent=2) + "\n")
    print("dfrotz", dict(Counter(states.values())))


def reduce_route(data, commands):
    """Confirm a dfrotz result and remove unnecessary commands on a clean VM."""
    from zwalker.replay import boot, command, is_death, verify
    from zwalker.search import LOSS, VICTORY

    victory = re.compile(VICTORY)
    vm, opening = boot(data, 1)
    if victory.search(opening):  # Janitor starts with a simulated win.
        return None
    start = vm.save_state()

    def winning_prefix(trial):
        vm.restore_state(start)
        for i, action in enumerate(trial):
            if vm.finished:
                break
            text = command(vm, action)
            if is_death(text) or LOSS.search(text):
                break
            if victory.search(text):
                return trial[:i+1]
        return None

    route = winning_prefix(commands)
    if not route:
        return None
    for action in dict.fromkeys(route):
        if winning_prefix([action]):
            route = [action]
            break
    i = 0
    while i < len(route) - 1:
        shorter = winning_prefix(route[:i] + route[i+1:])
        if shorter:
            route = shorter
        else:
            i += 1
    criteria = {"WIN_TEXT": VICTORY, "WIN_TEXT_SUFFICIENT": "1"}
    result = verify(data, route, criteria, [1], literal=True)
    return result if result["won"] else None


def confirm_banners(stories, output):
    from zwalker.replay import save_solution
    probe = json.loads((output / "dfrotz.json").read_text())
    for digest, state in probe["results"].items():
        if state != "banner" or digest not in stories or stories[digest]["version"] in (6, 7):
            continue
        path = story_path(digest, stories[digest])
        try:
            best = reduce_route(path.read_bytes(), probe["commands"])
            if best:
                save_solution(output / "short" / f"{digest}.json", path.relative_to(REPO), best)
                print("Short route", stories[digest]["sources"][0], best["commands"], flush=True)
            else:
                print("Unconfirmed banner", stories[digest]["sources"][0], flush=True)
        except Exception as exc:
            print("Replay error", digest[:12], str(exc), flush=True)


def csv_text(text):
    """Prevent spreadsheet formulas in externally supplied fields."""
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def title_report(stories, verified, output):
    """Match catalog identifiers or unambiguous download links and ZIP members."""
    exports = sorted((CACHE / "info/ifdb").glob("ifdb-archive-*.zip"))
    if not exports:
        return
    records = defaultdict(lambda: {"links": set(), "title": "", "ifids": set()})
    ifdb_links(exports[-1], records=records)
    matches = defaultdict(list)
    identifiers = defaultdict(set)
    for digest, row in stories.items():
        if row.get("test"):
            continue
        if row.get("ifid"):
            identifiers[row["ifid"]].add(digest)
        for origin in row["sources"]:
            path, _, member = origin.partition("!")
            if path.startswith("archive/"):
                matches[path[8:]].append((member, digest))
            elif path.startswith("ifdb/"):
                matches[Path(path).name[:16]].append((member, digest))
    matched = won = total = by_url = linked = 0
    with (output / "ifdb.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["title", "listing", "matched_builds", "verified_builds", "digests",
                         "download_urls", "matched_by_url", "matched_by_ifid"])
        for gid, row in sorted(records.items(), key=lambda entry: entry[1]["title"]):
            by_id = {h for ifid in row["ifids"] for h in identifiers.get(ifid, ())}
            if not (row["links"] or by_id or any(i.startswith("ZCODE-") for i in row["ifids"])):
                continue
            total += 1
            found = set()
            for url, primary in row["links"]:
                parts = urlsplit(url)
                if (parts.hostname in (HOST, "www." + HOST, "mirror." + HOST)
                        and parts.path.startswith("/if-archive/")):
                    key = unquote(parts.path[len("/if-archive/"):])
                else:
                    key = hashlib.sha256(url.encode()).hexdigest()[:16]
                options = matches[key]
                if primary and primary != "NULL":
                    name = unquote(primary).replace("\\", "/").casefold().split("/")[-1]
                    options = [(m, h) for m, h in options
                               if m.casefold().split("/")[-1].split("!")[-1] == name]
                choices = {h for _, h in options}
                if len(choices) == 1:
                    found.update(choices)
            url_count = len(found)
            by_url += bool(found)
            found.update(by_id)
            linked += bool(row["links"] and found)
            victories = found.intersection(verified)
            matched += bool(found)
            won += bool(victories)
            writer.writerow([csv_text(row["title"]), "https://ifdb.org/viewgame?id=" + gid,
                             len(found), len(victories), " ".join(sorted(found)),
                             csv_text(" | ".join(sorted({url for url, _ in row["links"]}))),
                             url_count, len(by_id)])
    print(by_url, "matched by download,", linked, "linked listings matched including IFIDs")
    print(total, "IFDB listings identified,", matched, "matched,", won, "with verified records")


def win_report(registered, output):
    """Show the exact replays for published, archive and compiler builds."""
    entries = {}
    registry = json.loads((ROUTES / "verified.json").read_text())
    names = {spec["sha256"]: name for name, spec in registry.items()}
    records = [REPO / path for path in registered.values()]
    records.extend(sorted((REPO / "build/verified").glob("*.src.*.json")))
    for path in records:
        data = json.loads(path.read_text())
        digest = data["story_sha256"]
        if not data.get("won") or data.get("died") or digest in entries:
            continue
        if ".src." in path.name:
            track, name = "Zorkie", path.name.split(".src.")[0]
        elif path.parent == REPO / "solutions":
            track, name = "published", path.name.split("_verified.")[0]
        else:
            name = names.get(digest, Path(data["game"]).name)
            spec = registry.get(name, {})
            if "core" in spec or "from_route" in spec or "derived_from" in spec:
                track = "other release"
            elif "prefix_length" in spec:
                track = "assisted search"
            else:
                track = "archive search" if "commands" in spec or spec.get("unguided") else "archive guide"
        record = path.relative_to(REPO) if REPO in path.parents else path
        entries[digest] = [csv_text(name), track, len(data["commands"]), data["rng_seed"],
                           digest, str(record)]
    with (output / "wins.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["game", "track", "commands", "seed", "sha256", "record"])
        writer.writerows(sorted(entries.values()))
    print(len(entries), "verified builds including local compiler records")


def report(stories, output):
    """List every exact build, including failures and unknown results."""
    output.mkdir(parents=True, exist_ok=True)
    frotz = output / "dfrotz.json"
    external = json.loads(frotz.read_text())["results"] if frotz.exists() else {}
    registered = {}
    for path in (REPO / "solutions").glob("*_verified.json"):
        record = json.loads(path.read_text())
        if record.get("won") and not record.get("died") and record.get("story_sha256") in stories:
            registered[record["story_sha256"]] = str(path.relative_to(REPO))
    for digest in stories:
        path = output / "replays" / f"{digest}.json"
        if path.is_file():
            record = json.loads(path.read_text())
            if record.get("won") and not record.get("died") and record.get("story_sha256") == digest:
                registered[digest] = str(path.relative_to(REPO) if REPO in path.parents else path)
    counts = Counter()
    with (output / "coverage.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["source", "version", "release", "serial", "sha256", "boot",
                         "smoke", "search", "attempts", "error", "dfrotz", "verified_route", "aliases", "ifid"])
        for digest, row in stories.items():
            path = output / "results" / f"{digest}.json"
            result = json.loads(path.read_text()) if path.exists() else {}
            state = result.get("status", "untested")
            counts[state] += 1
            writer.writerow([row["sources"][0], row["version"], row["release"], csv_text(row["serial"]),
                             digest, result.get("boot", ""), state, result.get("search", ""),
                             result.get("attempts", ""), result.get("error", ""),
                             external.get(digest, ""), registered.get(digest, ""),
                             " | ".join(row["sources"][1:]), csv_text(row["ifid"])])
    print("Coverage", dict(counts))
    print(len(registered), "distinct stories with verified records")
    print(output / "coverage.csv")
    win_report(registered, output)
    title_report(stories, registered, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Get the public IF Archive files")
    parser.add_argument("--guides", action="store_true", help="Include additional plain guides with --fetch")
    parser.add_argument("--check", action="store_true", help="Start each story and send look and inventory")
    parser.add_argument("--attempts", type=int, default=0, help="Search attempts per story after the smoke test")
    parser.add_argument("--seconds", type=int, default=20, help="Time limit per story on POSIX systems")
    parser.add_argument("--jobs", type=int, default=3, help="Concurrent tests")
    parser.add_argument("--resume", action="store_true", help="Reuse prior checks with the same or larger budget")
    parser.add_argument("--dfrotz", action="store_true", help="Test the files separately with dfrotz")
    parser.add_argument("--confirm", action="store_true", help="Check dfrotz banners and shorten the command lists")
    parser.add_argument("--out-dir", type=Path, default=REPO / "build/archive")
    args = parser.parse_args()
    if args.seconds < 1 or args.jobs < 1 or args.attempts < 0:
        parser.error("Use positive time and worker limits and a nonnegative search budget")
    if args.guides and not args.fetch:
        parser.error("--guides requires --fetch")
    status = fetch(args.guides) if args.fetch else 0
    stories = inventory()
    if args.check or args.attempts:
        check(stories, args.out_dir, args.jobs, args.attempts, args.seconds, args.resume)
    if args.dfrotz:
        cross_check(stories, args.out_dir, args.jobs)
    if args.confirm:
        confirm_banners(stories, args.out_dir)
    report(stories, args.out_dir)
    return status


if __name__ == "__main__":
    sys.exit(main())
