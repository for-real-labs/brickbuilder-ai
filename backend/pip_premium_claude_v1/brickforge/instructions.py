"""Building instructions as a PDF: cover, parts list with pictures, then one picture per step."""
from __future__ import annotations

import io
import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .ldraw import library, colour_name


def _img(im):
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    buf.seek(0)
    return ImageReader(buf)


def part_thumbs(rows, renderer, px=150, limit=140):
    thumbs = {}
    for r in rows[:limit]:
        text = f"0 thumb\n1 {r['color_code']} 0 0 0 1 0 0 0 1 0 0 0 1 {library().fname(r['part'])}\n"
        try:
            renderer.load(text, background="#ffffff", shadow=0.0)
            thumbs[(r["part"], r["color_code"])] = renderer.shot((-35, 28), px, px)
        except Exception:
            continue
    return thumbs


def write_instructions(model, steps, rows, renderer, ldr_text, path, title="LEGO model", prompt="", step_px=820):
    W, H = landscape(A4)
    c = canvas.Canvas(path, pagesize=(W, H))
    thumbs = part_thumbs(rows, renderer)
    renderer.load(ldr_text, background="#ffffff")
    renderer.set_step(-1, False)
    hero = renderer.shot("front-left", 900, 900)
    # ---- cover
    c.setFont("Helvetica-Bold", 26)
    c.drawString(40, H - 60, title[:60])
    c.setFont("Helvetica", 11)
    c.setFillColor(colors.HexColor("#444444"))
    words, line, y = prompt.replace("\n", " ").split(), "", H - 84
    for w in words:
        if c.stringWidth(line + " " + w, "Helvetica", 11) > 300:
            c.drawString(40, y, line.strip())
            y -= 15
            line = w
            if y < H - 260:
                line += " ..."
                break
        else:
            line += " " + w
    c.drawString(40, y, line.strip())
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 12)
    c.drawString(40, 70, f"{len(model)} parts  -  {len(rows)} different elements  -  {len(steps)} steps")
    c.drawImage(_img(hero), W - 500, 40, 460, 460)
    c.showPage()
    # ---- parts list
    cols, rowh, colw = 4, 46, (W - 80) / 4
    per_page = cols * int((H - 110) // rowh)
    for start in range(0, len(rows), per_page):
        c.setFont("Helvetica-Bold", 16)
        c.drawString(40, H - 45, "Parts list" + ("" if start == 0 else " (continued)"))
        for k, r in enumerate(rows[start:start + per_page]):
            col, row = k // int((H - 110) // rowh), k % int((H - 110) // rowh)
            x, y = 40 + col * colw, H - 70 - (row + 1) * rowh
            t = thumbs.get((r["part"], r["color_code"]))
            if t is not None:
                c.drawImage(_img(t), x, y + 2, 42, 42)
            c.setFont("Helvetica-Bold", 10)
            c.drawString(x + 46, y + 28, f"{r['qty']}x  {r['part']}")
            c.setFont("Helvetica", 7.5)
            c.drawString(x + 46, y + 17, r["name"][:40])
            c.drawString(x + 46, y + 7, r["color"].replace("_", " "))
        c.showPage()
    # ---- steps
    renderer.load(ldr_text, background="#ffffff")
    lib = library()
    for k, idxs in enumerate(steps):
        renderer.set_step(k, True)
        im = renderer.shot("front-left", step_px, step_px)
        c.setFont("Helvetica-Bold", 30)
        c.drawString(40, H - 60, str(k + 1))
        c.setFont("Helvetica", 9)
        c.setFillColor(colors.HexColor("#666666"))
        c.drawString(40, 28, f"{title[:50]}  -  step {k + 1} of {len(steps)}")
        c.setFillColor(colors.black)
        side = H - 60
        c.drawImage(_img(im), W - side - 30, 30, side, side)
        need = {}
        for i in idxs:
            p = model.placements[i]
            key = (lib.part_id(p.part), int(p.color))
            need[key] = need.get(key, 0) + 1
        y = H - 100
        c.setFont("Helvetica-Bold", 11)
        c.drawString(40, y, "Add:")
        y -= 8
        for (pid, code), q in sorted(need.items(), key=lambda kv: -kv[1]):
            y -= 44
            if y < 50:
                break
            t = thumbs.get((pid, code))
            if t is not None:
                c.drawImage(_img(t), 40, y, 40, 40)
            c.setFont("Helvetica-Bold", 10)
            c.drawString(86, y + 24, f"{q}x  {pid}")
            c.setFont("Helvetica", 7.5)
            c.drawString(86, y + 13, colour_name(code).replace("_", " "))
        c.showPage()
    renderer.set_step(-1, False)
    c.save()
