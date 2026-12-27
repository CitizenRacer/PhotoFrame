"""Home-only shared album sync. Never log remote URLs, response bodies or exceptions."""
import hashlib
import io
import json
import os
import re
import time
import threading
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode
from urllib.request import (build_opener, HTTPRedirectHandler, HTTPCookieProcessor,
                            ProxyHandler, Request)
from PIL import Image, ImageOps

# Restrict every hop, including short-link redirects. Never forward credentials
# via arbitrary proxies, redirects, Referer headers or third-party services.
PHOTO = "photos.google.com"
SHORT = "photos.app.goo.gl"
MEDIA = "lh3.googleusercontent.com"


def validate(url, allowed):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in allowed:
        raise ValueError("Unexpected album destination")
    return parts


class GoogleOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old = urlsplit(req.full_url).hostname
        validate(newurl, {MEDIA} if old == MEDIA else {PHOTO})
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetcher():
    """One isolated cookie jar per sync allows anonymous album pagination."""
    client = build_opener(ProxyHandler({}), GoogleOnly(), HTTPCookieProcessor(CookieJar()))

    def fetch(url, data=None):
        validate(url, {SHORT, PHOTO, MEDIA})
        headers = {"User-Agent": "Mozilla/5.0"}
        if data:
            headers.update({"X-Same-Domain": "1", "Origin": "https://" + PHOTO})
        with client.open(Request(url, data=data, headers=headers), timeout=30) as response:
            # Bound memory even if a service returns an unexpected document.
            limit = 24 * 1024 * 1024
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise ValueError("Oversized response")
            return response.geturl(), raw
    return fetch


def entries(secret, fetch):
    """Parse Google's undocumented anonymous web format. Fail closed on drift."""
    validate(secret, {SHORT, PHOTO})
    final, raw = fetch(secret)
    page = validate(final, {PHOTO})
    if not page.path.startswith("/share/"):
        raise ValueError("No shared album")
    html = raw.decode()
    media = re.compile(r'https://lh3\.googleusercontent\.com/pw/[\w-]+')
    yield from media.findall(html)
    cursor = re.search(r'"(AH_uQ[\w-]{20,})"', html)
    if not cursor:
        return
    token = cursor[1]
    album_id = page.path.rsplit("/", 1)[-1]
    key = parse_qs(page.query).get("key", [""])[0]
    # The next-page RPC requires the page's session and build identifiers.
    params = {"rpcids": "snAcKc", "source-path": page.path, "rt": "c",
              "f.sid": re.search(r'"FdrFJe":"(-?\d+)"', html)[1],
              "bl": re.search(r"boq_photosuiserver_[\w.]+", html)[0]}
    seen = set()
    while token:
        if token in seen or len(seen) >= 100:
            raise ValueError("Invalid pagination")
        seen.add(token)
        params["_reqid"] = 100000 + len(seen)
        args = json.dumps([album_id, token, None, key])
        form = urlencode({"f.req": json.dumps([[["snAcKc", args, None, "generic"]]])})
        endpoint = "https://" + PHOTO + "/_/PhotosUi/data/batchexecute?"
        _, response = fetch(endpoint + urlencode(params), form.encode())
        text = response.decode()
        envelope, _ = json.JSONDecoder().raw_decode(text, text.index('[["wrb.fr"'))
        result = json.loads(envelope[0][2])
        for item in result[1] or []:
            if not media.fullmatch(item[1][0]):
                raise ValueError("Unexpected media reference")
            yield item[1][0]
        token = result[2]


# Serialize exclusion changes with the last step of image publication. Network
# requests never hold this lock, so a slow download cannot block the gallery.
changes = threading.RLock()


def exclusions(folder):
    """Newest batch last. Store digests only, never photos or source links."""
    path = folder / ".excluded.json"
    return json.loads(path.read_text()) if path.exists() else []


def excluded(folder, stem, digest=None):
    # A Google media reference can change. Match identical JPEG bytes too.
    return any(stem in batch or (digest and digest in batch.values())
               for batch in exclusions(folder))


def edit(folder, paths=(), undo=False):
    """Persist the exclusion before unlinking, so a restart cannot undo it."""
    with changes:
        history = exclusions(folder)
        if undo:
            if history:
                history.pop()
        else:
            batch = {p.stem: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
            if not batch:
                raise ValueError("No selection")
            history.append(batch)
        tmp = folder / ".excluded.tmp"
        tmp.write_text(json.dumps(history))
        tmp.replace(folder / ".excluded.json")
        for path in paths:
            path.unlink(missing_ok=True)


def sync(folder, secret, fetch):
    """Cache normalized portraits atomically. Mark skipped images to save bandwidth."""
    urls = dict.fromkeys(entries(secret, fetch))
    if not urls:
        raise ValueError("No media found")
    keep = set()
    for url in urls:
        stem = hashlib.sha256(url.encode()).hexdigest()
        target = folder / (stem + ".jpg")
        skipped = target.with_suffix(".skip")
        keep.update((target, skipped))
        if excluded(folder, stem):
            target.unlink(missing_ok=True)
            continue
        if target.exists() or skipped.exists():
            continue
        # Ask Google for a bounded rendition without cropping. Never use a
        # server-supplied filename, since it could contain personal information.
        _, body = fetch(url + "=w2400-h3200")
        with Image.open(io.BytesIO(body)) as src:
            if src.width * src.height > 16000000:
                raise ValueError("Unexpected dimensions")
            upright = ImageOps.exif_transpose(src)
            if upright.width >= upright.height:
                skipped.touch()
                continue
            tmp = target.with_suffix(".part")
            upright.convert("RGB").save(tmp, "JPEG", quality=94)
            with changes:
                if excluded(folder, stem, hashlib.sha256(tmp.read_bytes()).hexdigest()):
                    tmp.unlink()
                else:
                    tmp.replace(target)
    # Only prune managed cache entries after the entire sync succeeded.
    for path in folder.iterdir():
        if path not in keep and re.fullmatch(r"[a-f0-9]{64}\.(jpg|skip)", path.name):
            path.unlink()


def worker(folder):
    """Reload secrets each cycle. Suppress exception details containing signed URLs."""
    while True:
        try:
            secret = os.getenv("GOOGLE_PHOTOS_ALBUM_URL") or Path(
                "/config/GOOGLE_PHOTOS_ALBUM_URL").read_text().strip()
            sync(folder, secret, fetcher())
            print("Album sync complete", flush=True)
        except Exception:
            print("Album sync failed or empty. Retaining cached photos.", flush=True)
        time.sleep(3600)
