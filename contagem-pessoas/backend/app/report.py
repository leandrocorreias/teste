"""Geração de imagens anotadas e relatórios (CSV, HTML imprimível, JSON)."""
from __future__ import annotations

import base64
import csv
import html
import io
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

ACTIVE = (16, 185, 129)
MANUAL = (59, 130, 246)
OUTSIDE = (148, 163, 184)
REMOVED = (239, 68, 68)


def _font(size: int):
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def annotate(image_path: Path, photo: dict[str, Any], max_side: int | None = None) -> Image.Image:
    img = Image.open(image_path).convert("RGB")
    if max_side and max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.LANCZOS)
    w, h = img.size
    draw = ImageDraw.Draw(img, "RGBA")
    r = max(10, int(min(w, h) * 0.012))
    font = _font(int(r * 1.1))
    roi = photo.get("roi")
    if roi:
        pts = [(x * w, y * h) for x, y in roi]
        draw.polygon(pts, outline=(250, 204, 21, 255), width=max(2, r // 4))
    for m in photo.get("marks", []):
        if m["removed"]:
            continue
        cx, cy = m["x"] * w, m["y"] * h
        color = OUTSIDE if not m["in_roi"] else (MANUAL if m["source"] == "manual" else ACTIVE)
        if m.get("x1") is not None and m["in_roi"]:
            draw.rectangle(
                (m["x1"] * w, m["y1"] * h, m["x2"] * w, m["y2"] * h),
                outline=color + (200,),
                width=max(1, r // 5),
            )
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color + (230,), outline=(255, 255, 255))
        if m["number"] is not None:
            draw.text((cx, cy), str(m["number"]), fill=(255, 255, 255), font=font, anchor="mm")
    return img


def to_jpeg_bytes(img: Image.Image, quality: int = 90) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def csv_report(data: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    s = data["survey"]
    w.writerow(["Contagem", s["name"]])
    w.writerow(["Local", s["location"]])
    w.writerow(["Criada em", s["created_at"]])
    w.writerow(["Total consolidado", data["total"]])
    w.writerow(["Completa", "sim" if data["complete"] else "não"])
    w.writerow([])
    w.writerow(["Setor", "Status", "Contagem", "Foto de referência", "Fotos no setor"])
    for sec in data["sectors"]:
        w.writerow(
            [
                sec["name"],
                sec["status"],
                "" if sec["count"] is None else sec["count"],
                sec["reference_photo_id"] or "",
                len(sec["photo_ids"]),
            ]
        )
    w.writerow([])
    w.writerow(
        [
            "Foto",
            "Arquivo",
            "Setor",
            "Referência do setor",
            "Contagem final",
            "Automática",
            "Removidas",
            "Adicionadas",
            "Contagem manual (ref.)",
            "Modelo",
            "Largura",
            "Altura",
        ]
    )
    sector_names = {sec["id"]: sec["name"] for sec in data["sectors"]}
    ref_ids = {sec["reference_photo_id"] for sec in data["sectors"]}
    for p in data["photos"]:
        meta = p.get("detection_meta") or {}
        w.writerow(
            [
                p["id"],
                p["original_name"],
                sector_names.get(p["sector_id"], ""),
                "sim" if p["id"] in ref_ids else "não",
                p["count"],
                p["auto_in_roi"],
                p["removed_auto"],
                p["manual_added"],
                "" if p["reference_count"] is None else p["reference_count"],
                (meta.get("params") or {}).get("model", ""),
                p["width"],
                p["height"],
            ]
        )
    for p in data["photos"]:
        if not p.get("marks"):
            continue
        w.writerow([])
        w.writerow([f"Marcações da foto {p['id']}", "x (px)", "y (px)", "origem", "confiança"])
        for m in sorted(
            (m for m in p["marks"] if m["number"] is not None), key=lambda m: m["number"]
        ):
            w.writerow(
                [
                    m["number"],
                    round(m["x"] * p["width"]),
                    round(m["y"] * p["height"]),
                    m["source"],
                    "" if m["score"] is None else f"{m['score']:.3f}",
                ]
            )
    return buf.getvalue()


def _fmt(v: Any, pct: bool = False) -> str:
    if v is None:
        return "—"
    if pct:
        return f"{v * 100:.1f}%"
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v)


def html_report(data: dict[str, Any], images: dict[int, bytes]) -> str:
    s = data["survey"]
    e = html.escape
    status_txt = {"ok": "OK", "empty": "Sem foto", "needs_choice": "Escolher foto de referência"}
    sector_rows = "".join(
        f"<tr><td>{e(sec['name'])}</td><td>{status_txt.get(sec['status'], sec['status'])}</td>"
        f"<td class=n>{_fmt(sec['count'])}</td><td class=n>{sec['reference_photo_id'] or '—'}</td>"
        f"<td class=n>{len(sec['photo_ids'])}</td></tr>"
        for sec in data["sectors"]
    )
    warnings = "".join(f"<li>{e(w)}</li>" for w in data["warnings"])
    sector_names = {sec["id"]: sec["name"] for sec in data["sectors"]}
    ref_ids = {sec["reference_photo_id"] for sec in data["sectors"]}
    photo_blocks = []
    for p in data["photos"]:
        if p["id"] not in images:
            continue
        b64 = base64.b64encode(images[p["id"]]).decode()
        meta = p.get("detection_meta") or {}
        params = meta.get("params") or {}
        photo_blocks.append(
            f"""<section class=photo>
<h3>Foto {p['id']} — {e(p['original_name'])}</h3>
<p>Setor: <b>{e(sector_names.get(p['sector_id'], 'sem setor'))}</b> ·
{'<b>foto de referência</b>' if p['id'] in ref_ids else 'não contabilizada'} ·
Contagem: <b>{p['count']}</b> (automática {p['auto_in_roi']}, removidas {p['removed_auto']},
adicionadas {p['manual_added']}) · Resolução {p['width']}×{p['height']} ·
Modelo {e(str(params.get('model', '—')))} / fragmentos {params.get('slice_size', '—')}px</p>
<img src="data:image/jpeg;base64,{b64}" alt="Foto {p['id']} anotada"></section>"""
        )
    acc = data["accuracy"]
    av, fv, corr = acc["auto_vs_reference"], acc["final_vs_reference"], acc["corrections"]
    acc_html = f"""<table><tr><th></th><th>n</th><th>MAE</th><th>MAPE</th><th>Viés</th><th>Acurácia do total</th></tr>
<tr><td>Automática × manual</td><td class=n>{_fmt(av and av['n'])}</td><td class=n>{_fmt(av and av['mae'])}</td>
<td class=n>{_fmt(av and av['mape'], True)}</td><td class=n>{_fmt(av and av['bias'])}</td><td class=n>{_fmt(av and av['total_accuracy'], True)}</td></tr>
<tr><td>Corrigida × manual</td><td class=n>{_fmt(fv and fv['n'])}</td><td class=n>{_fmt(fv and fv['mae'])}</td>
<td class=n>{_fmt(fv and fv['mape'], True)}</td><td class=n>{_fmt(fv and fv['bias'])}</td><td class=n>{_fmt(fv and fv['total_accuracy'], True)}</td></tr></table>
<p>Correções: {corr['removed_auto']} detecções removidas (falsos positivos), {corr['manual_added']} adicionadas (falsos negativos).
Precisão estimada {_fmt(corr['precision'], True)} · Revocação estimada {_fmt(corr['recall'], True)}.</p>"""
    return f"""<!doctype html><html lang=pt-BR><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Relatório — {e(s['name'])}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:24px;color:#0f172a}}
h1{{margin:0 0 4px}} .muted{{color:#64748b}}
.total{{font-size:48px;font-weight:800;margin:12px 0}}
table{{border-collapse:collapse;width:100%;margin:12px 0}}
td,th{{border:1px solid #cbd5e1;padding:6px 8px;text-align:left}} .n{{text-align:right}}
.warn{{background:#fef3c7;padding:8px 16px;border-radius:8px}}
.photo{{page-break-inside:avoid;margin:24px 0}} .photo img{{max-width:100%;border:1px solid #cbd5e1}}
@media print{{body{{margin:0}}}}
</style></head><body>
<h1>{e(s['name'])}</h1>
<div class=muted>{e(s['location'])} · criada em {e(s['created_at'])}</div>
<div class=total>{data['total']} pessoas</div>
<div class=muted>{'Contagem completa' if data['complete'] else 'Contagem INCOMPLETA — ver pendências'}.
Total = soma dos setores não sobrepostos, uma foto de referência por setor.</div>
{f'<ul class=warn>{warnings}</ul>' if warnings else ''}
<h2>Setores</h2>
<table><tr><th>Setor</th><th>Status</th><th>Contagem</th><th>Foto ref.</th><th>Fotos</th></tr>{sector_rows}</table>
<h2>Precisão</h2>{acc_html}
<h2>Fotos</h2>{''.join(photo_blocks)}
<p class=muted>Detecção por YOLO + inferência fatiada (SAHI), com revisão manual. Sem reconhecimento facial.</p>
</body></html>"""
