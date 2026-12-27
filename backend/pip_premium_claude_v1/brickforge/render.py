"""Renders LDraw models with three.js in headless Chrome (one persistent page per Renderer)."""
from __future__ import annotations

import base64
import io
import os
import sys

from PIL import Image, ImageDraw, ImageFont

from . import ROOT, LDRAW_DIR
from .ldraw import library

RENDER_DIR = os.path.join(ROOT, "render")
# three.js: the copy shipped next to the page, else the one npm installed in a standalone checkout
THREE_DIR = next((d for d in (os.path.join(RENDER_DIR, "three"), os.path.join(RENDER_DIR, "node_modules", "three"))
                  if os.path.isdir(d)), os.path.join(RENDER_DIR, "three"))
ORIGIN = "http://brickforge.local"
# Which browser draws the pictures: "chrome" is the machine's own Chrome with its graphics card (a Mac);
# "bundled" is the headless browser Playwright installed, drawing in software (a server without a display).
BROWSER = os.environ.get("BRICKFORGE_BROWSER") or ("chrome" if sys.platform == "darwin" else "bundled")
BROWSER_ENV = ("HOME", "PATH", "LANG", "TMPDIR", "DISPLAY")     # the browser gets no other variable of the host

VIEWS = {
    "front-left": (-35, 22), "front-right": (35, 22), "back-right": (145, 22), "back-left": (-145, 22),
    "front": (0, 8), "back": (180, 8), "left": (-90, 8), "right": (90, 8), "top": (0, 89),
    "hero": (-32, 18),
}


LOAD_OPTS = ("edges", "background", "shadow", "env", "edgeOpacity", "exposure", "conditional", "hemi", "key")
# presentation look: studio-white backdrop, soft seams, supersampled
STUDIO = {"background": "#eef0f3", "edgeOpacity": 0.4, "env": 0.5, "shadow": 0.28, "exposure": 0.78, "hemi": 0.25,
          "key": 2.6}


class Renderer:
    def __init__(self, headless: bool = True):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        try:
            if BROWSER == "chrome":
                self.browser = self._pw.chromium.launch(
                    channel="chrome", headless=headless,
                    args=["--enable-webgl", "--ignore-gpu-blocklist", "--use-angle=metal",
                          "--enable-gpu-rasterization", "--disable-background-timer-throttling"])
            else:
                self.browser = self._pw.chromium.launch(
                    headless=True,
                    args=["--enable-unsafe-swiftshader", "--ignore-gpu-blocklist",
                          "--disable-background-timer-throttling"],
                    env={k: os.environ[k] for k in BROWSER_ENV if k in os.environ})
        except Exception:
            self._pw.stop()
            raise
        self.page = self.browser.new_page(viewport={"width": 900, "height": 900}, device_scale_factor=1,
                                          service_workers="block")
        self.errors: list[str] = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)[:300]))
        self.page.on("console", lambda m: self.errors.append(m.text[:300]) if m.type == "error" else None)
        self.page.route("**/*", self._route)
        self.page.goto(ORIGIN + "/page.html")
        self.page.wait_for_function("window.bfReady === true", timeout=90000)
        self.loaded = None

    # ------------------------------------------------------------ file serving (no network)
    def _route(self, route, request):
        url = request.url
        if not url.startswith(ORIGIN):
            return route.abort()
        path = url[len(ORIGIN):].split("?", 1)[0]
        try:
            if path == "/page.html":
                return route.fulfill(status=200, content_type="text/html", body=open(
                    os.path.join(RENDER_DIR, "page.html"), encoding="utf-8").read())
            if path.startswith("/three/"):
                fp = os.path.realpath(os.path.join(THREE_DIR, path[len("/three/"):]))
                if fp.startswith(os.path.realpath(THREE_DIR)) and os.path.isfile(fp):
                    return route.fulfill(status=200, content_type="text/javascript",
                                         body=open(fp, encoding="utf-8").read())
                return route.fulfill(status=404, body="")
            if path.startswith("/ldraw/"):
                rel = path[len("/ldraw/"):]
                if rel.lower() == "ldconfig.ldr":
                    return route.fulfill(status=200, content_type="text/plain", body=open(
                        os.path.join(LDRAW_DIR, "LDConfig.ldr"), encoding="utf-8", errors="replace").read())
                lib = library()
                name = rel.replace("\\", "/")
                for pre in ("parts/", "p/", "models/"):
                    if name.lower().startswith(pre):
                        name = name[len(pre):]
                        break
                if lib.has(name):
                    return route.fulfill(status=200, content_type="text/plain", body=lib.text(name))
                return route.fulfill(status=404, body="")
        except Exception as e:  # noqa
            self.errors.append(f"route {path}: {e!r}"[:300])
        return route.fulfill(status=404, body="")

    # ------------------------------------------------------------ rendering
    def load(self, ldr_text: str, **opts) -> dict:
        info = self.page.evaluate("([t, o]) => window.bf.load(t, o)", [ldr_text, opts])
        self.loaded = info
        return info

    def shot(self, view="front-left", width=768, height=768, ss=1, **opts) -> Image.Image:
        az, el = VIEWS[view] if isinstance(view, str) else view
        url = self.page.evaluate("([a, e, w, h, o]) => window.bf.shot(a, e, w, h, o)",
                                 [az, el, width * ss, height * ss, opts])
        data = base64.b64decode(url.split(",", 1)[1])
        im = Image.open(io.BytesIO(data)).convert("RGB")
        if ss != 1:
            im = im.resize((width, height), Image.LANCZOS)
        return im

    def views(self, ldr_text: str, views=("front-left", "front-right", "back-right", "top"), size=512, **opts):
        self.load(ldr_text, **{k: v for k, v in opts.items() if k in LOAD_OPTS})
        return [self.shot(v, size, size) for v in views]

    def set_step(self, k: int, fade: bool = True) -> int:
        """Show building steps 0..k of the loaded model (k=-1 shows everything). Returns the last step index."""
        return int(self.page.evaluate("([k, f]) => window.bf.setStep(k, f)", [k, fade]))

    def close(self):
        try:
            self.browser.close()
        finally:
            self._pw.stop()


def _font(size):
    for p in ("/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/Supplemental/Arial.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def contact_sheet(images, labels=None, cols=2, pad=6, bg=(255, 255, 255), label_size=18) -> Image.Image:
    w, h = images[0].size
    rows = (len(images) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w + (cols + 1) * pad, rows * h + (rows + 1) * pad), bg)
    d = ImageDraw.Draw(sheet)
    f = _font(label_size)
    for k, im in enumerate(images):
        x = pad + (k % cols) * (w + pad)
        y = pad + (k // cols) * (h + pad)
        sheet.paste(im, (x, y))
        if labels:
            t = labels[k]
            tw = d.textlength(t, font=f)
            d.rectangle([x, y, x + tw + 12, y + label_size + 8], fill=(255, 255, 255))
            d.text((x + 6, y + 3), t, fill=(20, 20, 20), font=f)
    return sheet


def to_jpeg(im: Image.Image, quality=85) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()
