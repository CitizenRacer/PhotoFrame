"""Read-only album views served exclusively through the app's private ingress."""
import hashlib
import io
import re
import threading
from PIL import Image, ImageOps

PAGE = 24
# Prevent a phone opening dozens of full-resolution JPEGs in RAM at once.
workers = threading.BoundedSemaphore(2)


def catalog(folder):
    """Preserve rotation order without exposing source URLs or cache filenames."""
    return {hashlib.sha256(p.name.encode()).hexdigest()[:32]: p
            for p in sorted(folder.glob("*.jpg"))
            if re.fullmatch(r"[a-f0-9]{64}\.jpg", p.name) and not p.is_symlink() and p.is_file()}


def jpeg(path, small):
    """Re-encode without EXIF or other source metadata. Preserve the entire portrait."""
    with workers, Image.open(path) as source:
        source.draft("RGB", (400, 540) if small else (1200, 1600))
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((400, 540) if small else (1600, 2400), Image.Resampling.LANCZOS)
        image.info.clear()
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=84 if small else 92)
        return buf.getvalue()


HEADER = """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PhotoFrame · Cached portraits</title><style>
body{max-width:1060px;margin:auto;padding:18px;background:#f4f8fa;color:#193342;font:16px system-ui}
a{color:#145e58;text-decoration:none;font-weight:600}a:hover{text-decoration:underline}
nav{display:flex;justify-content:space-between;align-items:center;gap:8px;margin:20px 0}
nav a{background:#e1efeb;padding:10px;border-radius:8px}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(42%,155px),1fr));gap:12px}
img{display:block;width:100%;object-fit:contain;border-radius:9px;background:#e5ecee}
main img{aspect-ratio:3/4}main a:hover img{outline:3px solid #146258}
.large{height:72vh;background:#152528}h1{font-size:1.6rem;margin-bottom:6px}
button,label{font:inherit;cursor:pointer;padding:10px;border-radius:8px}
button{background:#146258;color:white;border:0}label{display:block;text-align:center}
input{width:18px;height:18px;vertical-align:middle}article:has(:checked){background:#fce3dc}
article{border-radius:10px}.tools{position:sticky;bottom:0;background:#f4f8fa;padding:12px 0}
</style>"""


def view(route, folder, token="", removed=0, last=0):
    """Use relative links so Home Assistant retains its session-specific ingress prefix."""
    files = catalog(folder)
    ids = list(files)
    total = len(ids)
    # Relative actions preserve the Home Assistant ingress prefix.
    def form(page):
        return (f'<form method="post" action="curate"><input type="hidden" name="csrf" value="{token}">'
                f'<input type="hidden" name="page" value="{page}">')

    grid = re.fullmatch(r"gallery-([1-9][0-9]{0,6})", route)
    if grid:
        page = int(grid[1])
        pages = max(1, (total + PAGE - 1)//PAGE)
        if page > pages:
            raise KeyError()
        start = (page-1)*PAGE
        prev = f'<a href="gallery-{page-1}">← Previous</a>' if page>1 else '<span></span>'
        nxt = f'<a href="gallery-{page+1}">Next →</a>' if page<pages else '<span></span>'
        nav = f'<nav>{prev}<span>Page {page} of {pages}</span>{nxt}</nav>'
        cards = ''.join(f'<article><a id="p{i}" href="view-{key}"><img loading="lazy" '
                        f'src="thumb-{key}" alt="Portrait {i+1}"></a>'
                        f'<label><input type="checkbox" name="photo" value="{key}"> Select</label></article>'
                        for i,key in enumerate(ids[start:start+PAGE],start))
        body = ('<a href="./">← PhotoFrame</a><h1>Cached portraits</h1>'
                f'{total} photos on the home server')
        if removed:
            body += (form(page) + f'<p>{removed} excluded · <button name="undo" value="1">'
                     f'Undo last removal ({last})</button></p></form>')
        if total:
            body += (nav + form(page) + '<main>' + cards + '</main><div class="tools">'
                     '<button>Remove selected</button> From rotation only. Google Photos stays unchanged.'
                     '</div></form>' + nav)
        else:
            body += '<p>No portraits cached yet.</p>'
    else:
        kind, _, key = route.partition("-")
        path = files[key]  # Only catalog entries can be read, never arbitrary paths.
        if kind in ("thumb", "image"):
            return "image/jpeg", jpeg(path, kind=="thumb")
        if kind != "view":
            raise KeyError()
        i = ids.index(key)
        body = (f'<a href="gallery-{i//PAGE+1}#p{i}">← All portraits</a>'
                f'<nav><a href="view-{ids[i-1]}">← Previous</a>{i+1} of {total}'
                f'<a href="view-{ids[(i+1)%total]}">Next →</a></nav>'
                f'<img class="large" src="image-{key}" alt="Portrait {i+1}">'
                + form(i//PAGE+1) + f'<p><button name="photo" value="{key}">Remove from cache</button>'
                ' Keeps the original in Google Photos.</p></form>')
    return "text/html; charset=utf-8", (HEADER + body).encode()
