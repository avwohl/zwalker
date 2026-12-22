#!/usr/bin/env python3
"""Get direct Z-machine downloads from selected IFDB hosts over HTTPS."""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import hashlib
import http.client
import json
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import quote, urljoin, urlsplit
from zipfile import ZipFile, BadZipFile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from scripts.archive_corpus import CACHE, HEADERS, STORIES, ifdb_links, zcode

# Only use the enumerated public file hosts. Do not follow arbitrary redirects
# from the database or pass cookies and credentials to download servers.
HOSTS = set("""
github.com raw.githubusercontent.com objects.githubusercontent.com
release-assets.githubusercontent.com www.fiction-interactive.fr fiction-interactive.fr
eblong.com www.eblong.com plover.net  ifiction.free.fr mattweiner.net incanus.caad.club
ifwizz.de www.caad.es caad.es genericgeekgirl.com s3-eu-west-1.amazonaws.com
playfic.com curiousdannii.github.io www.marcovallarino.it www.avvtestuali.altervista.org
anamnese.online.fr chaoseed.com hlabrande.fr howtophil.com www.edlbauer.de www.textfire.de
if-forum.org introcomp.org doopnet.com microheaven.com ulukos.com www.fullyramblomatic.com
www.panix.com www.ricordius.com www.springthing.net springthing.net www.andromedalegacy.com
xkqr.org forum.ifzentrale.de media.textadventures.co.uk pitermos.niccolai.cc sijnstra.com
templaro.com textfire.de www.allthingsjacq.com www.avventuretestuali.com www.jjguest.com
web.archive.org
2018.caltechpuzzlehunt.org adamcadre.ac aifcommunity.org archive.org auraes.free.fr
carringtonvanston.net dist.saugus.net distractionware.com dl.dropbox.com
download1072.mediafire.com felix.plesoianu.ro fentonville.co.uk gitlab.com hactrn.ch
hansprestige.com hd0.linusakesson.net html-classic.itch.zone ifiction.pageturner.de
instamatique.com intfiction.org irapt.org jayisgames.com jennykbrennan.com jmac.org
joshware.com k003.kiwi6.com k004.kiwi6.com kangourou.di.unimi.it kevan.org lars.d.umn.edu
lilith.cc lilith.gotdns.org liveplaylearn.com ludusnovus.net luis.net matthewja.webs.com
meadstelzer.com myspace.aamu.edu nitku.net p0wn3dgames.weebly.com pintman.yourweb.de
raddial.com rcveeder.net rinform.org rinform.stormway.ru rjbs.manxome.org rpgmaker.net
selfloud.net sites.google.com skwirl.com somekidwithhtml.drivehq.com spot.colorado.edu
tanan.de teksteventyr.dk textpaeckchen.org tinysubversions.com tutorialprofessor.net
v6p9d9t4.ssl.hwcdn.net weirdfellows.com www.beimax.de www.castleprincessdragon.com
www.chuckbartholomew.com www.coolpants.co.uk www.copyriot.com www.crummy.com www.cs.ucsd.edu
www.derekoneill.ca www.dropbox.com www.fibretigre.com www.flavorplex.com www.fourcoffees.com
www.glorioustrainwrecks.com www.herr-rau.de www.hlabrande.fr www.huxter.org www.infocom-if.org
www.instamatique.com www.intaligo.com www.jerith.za.net www.jtworld.net www.jwhitham.org
www.leavventure.altervista.org www.martin-oehm.de www.mirality.co.nz www.nigeljayne.ca
www.nitku.net www.pageturner.de www.pegamoosegames.com www.plover.net www.saugus.net
www.seasip.info www.shift838.com www.sibylmoon.com www.textfyre.com www.textpaeckchen.org
www.uni-koblenz.de ynd.stormway.ru zilf.io
""".split())
LIMIT = 32 << 20
LOCK = threading.Lock()
NEXT = {}


def download(url):
    initial = urlsplit(url)
    name = re.sub(r"[^a-zA-Z0-9._-]", "_", initial.path.split("/")[-1])[-100:]
    key = hashlib.sha256(url.encode()).hexdigest()[:16]
    target = CACHE / "ifdb" / initial.hostname / f"{key}-{name}"
    if target.is_file():
        return "cached"
    if initial.hostname == "github.com":
        url = re.sub(r"github.com/([^/]+/[^/]+)/(?:raw|blob)/", r"raw.githubusercontent.com/\1/", url)
    for _ in range(4):
        parts = urlsplit(url)
        host = parts.hostname
        if host not in HOSTS or parts.username or parts.port:
            return "unlisted redirect"
        with LOCK:
            start = max(time.monotonic(), NEXT.get(host, 0))
            NEXT[host] = start + (1.0 if host == "web.archive.org" else 0.6)
        time.sleep(max(0, start - time.monotonic()))
        conn = http.client.HTTPSConnection(host, timeout=10)
        try:
            path = quote(parts.path, safe="/%:@+-_,()~")
            if parts.query:
                path += "?" + quote(parts.query, safe="=&%+")
            conn.request("GET", path, headers=HEADERS)
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(url, response.getheader("Location", ""))
                continue
            if response.status == 429:
                with LOCK:
                    NEXT[host] = time.monotonic() + 60
            if response.status != 200:
                return f"HTTP {response.status}"
            if int(response.getheader("Content-Length", "0")) > LIMIT:
                return "size limit"
            data = response.read(LIMIT + 1)
            if len(data) > LIMIT:
                return "size limit"
            if data.startswith(b"PK"):
                from io import BytesIO
                with ZipFile(BytesIO(data)) as archive:
                    if not any(STORIES.search(n) for n in archive.namelist()):
                        return "no story in ZIP"
            elif not zcode(data):
                return "no story"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return "downloaded"
        except (OSError, http.client.HTTPException, ValueError, BadZipFile) as exc:
            return type(exc).__name__
        finally:
            conn.close()
    return "redirect limit"


def main():
    exports = sorted((CACHE / "info/ifdb").glob("ifdb-archive-*.zip"))
    if not exports:
        sys.exit("Run scripts/archive_corpus.py --fetch first")
    urls = set()
    ifdb_links(exports[-1], urls)
    direct = set()
    for url in urls:
        parts = urlsplit(url)
        if (parts.hostname in HOSTS and parts.scheme in ("http", "https")
                and (STORIES.search(parts.path) or parts.path.lower().endswith(".zip"))
                and not parts.query):
            direct.add(url)
    print("Selected", len(direct), "public download links", flush=True)
    # Interleave hosts to avoid bursts and keep slow hosts from blocking others.
    paths = sorted(direct, key=lambda s: hashlib.sha256(s.encode()).digest())
    with ThreadPoolExecutor(4) as pool:
        results = {}
        for url, state in zip(paths, pool.map(download, paths)):
            results[url] = state
            if len(results) % 50 == 0:
                print(len(results), dict(Counter(results.values())), flush=True)
    (CACHE / "ifdb-downloads.json").write_text(json.dumps(results, indent=2) + "\n")
    print(dict(Counter(results.values())))


if __name__ == "__main__":
    main()
