"""Regras de negócio: contagem por foto, consolidação por setor e métricas de precisão.

Regra central de consolidação (evita dupla contagem):
  * O ambiente é dividido em setores NÃO sobrepostos.
  * Cada setor contribui com a contagem de UMA única foto (a "foto de referência").
  * Fotos do mesmo setor NUNCA são somadas automaticamente, pois podem cobrir
    áreas sobrepostas. Se um setor tiver mais de uma foto e nenhuma marcada como
    referência, o setor fica pendente e não entra no total.
  * Opcionalmente, uma região (polígono) delimita a parte da foto que pertence
    ao setor; marcações fora dela não são contadas.
"""
from __future__ import annotations

from typing import Any

from .db import Database, loads
from .metrics import count_metrics
from .geometry import numbering_order, point_in_polygon


def photo_marks(db: Database, photo: dict[str, Any]) -> list[dict[str, Any]]:
    marks = db.query("SELECT * FROM marks WHERE photo_id = ? ORDER BY id", (photo["id"],))
    roi = loads(photo.get("roi"))
    for m in marks:
        m["removed"] = bool(m["removed"])
        m["in_roi"] = point_in_polygon(m["x"], m["y"], roi) if roi else True
        m["number"] = None
    countable = [(m["id"], m["x"], m["y"]) for m in marks if not m["removed"] and m["in_roi"]]
    order = {mid: i + 1 for i, mid in enumerate(numbering_order(countable))}
    for m in marks:
        m["number"] = order.get(m["id"])
    return marks


def photo_summary(db: Database, photo: dict[str, Any], with_marks: bool = False) -> dict[str, Any]:
    marks = photo_marks(db, photo)
    in_roi = [m for m in marks if m["in_roi"]]
    auto_in_roi = [m for m in in_roi if m["source"] == "auto"]
    out = {
        **photo,
        "counted": bool(photo["counted"]),
        "roi": loads(photo.get("roi")),
        "detection_meta": loads(photo.get("detection_meta")),
        "count": sum(1 for m in in_roi if not m["removed"]),
        "auto_in_roi": len(auto_in_roi),
        "removed_auto": sum(1 for m in auto_in_roi if m["removed"]),
        "manual_added": sum(1 for m in in_roi if m["source"] == "manual" and not m["removed"]),
        "outside_roi": sum(1 for m in marks if not m["in_roi"] and not m["removed"]),
    }
    out.pop("original_file", None)
    out.pop("display_file", None)
    if with_marks:
        out["marks"] = marks
    return out


def consolidate(db: Database, survey_id: int) -> dict[str, Any]:
    survey = db.one("SELECT * FROM surveys WHERE id = ?", (survey_id,))
    if survey is None:
        raise KeyError(survey_id)
    sectors = db.query(
        "SELECT * FROM sectors WHERE survey_id = ? ORDER BY position, id", (survey_id,)
    )
    photos = [
        photo_summary(db, p)
        for p in db.query("SELECT * FROM photos WHERE survey_id = ? ORDER BY id", (survey_id,))
    ]
    warnings: list[str] = []
    sector_out = []
    total = 0
    complete = bool(sectors)
    for s in sectors:
        sp = [p for p in photos if p["sector_id"] == s["id"]]
        done = [p for p in sp if p["status"] == "done"]
        chosen = next((p for p in done if p["counted"]), None)
        status = "ok"
        if chosen is None and len(done) == 1:
            chosen = done[0]
        if chosen is None:
            complete = False
            if not done:
                status = "empty"
                warnings.append(f"Setor '{s['name']}' sem foto processada.")
            else:
                status = "needs_choice"
                warnings.append(
                    f"Setor '{s['name']}' tem {len(done)} fotos: escolha a foto de referência "
                    "(fotos do mesmo setor não são somadas para evitar dupla contagem)."
                )
        count = chosen["count"] if chosen else None
        if count is not None:
            total += count
        sector_out.append(
            {
                **s,
                "status": status,
                "count": count,
                "reference_photo_id": chosen["id"] if chosen else None,
                "photo_ids": [p["id"] for p in sp],
            }
        )
    unassigned = [p for p in photos if p["sector_id"] is None]
    if unassigned:
        warnings.append(f"{len(unassigned)} foto(s) sem setor não entram na contagem.")
    if not sectors:
        warnings.append("Crie ao menos um setor.")
    failed = [p for p in photos if p["status"] == "error"]
    if failed:
        warnings.append(f"{len(failed)} foto(s) com erro de processamento.")
    return {
        "survey": survey,
        "sectors": sector_out,
        "photos": photos,
        "total": total,
        "complete": complete,
        "warnings": warnings,
        "accuracy": accuracy(photos),
    }


def accuracy(photos: list[dict[str, Any]]) -> dict[str, Any]:
    """Compara a contagem automática e a corrigida com a contagem manual de referência
    (feita por uma pessoa, de forma independente, na mesma foto/região)."""
    rows = []
    for p in photos:
        if p.get("status") != "done":
            continue
        auto_tp = p["auto_in_roi"] - p["removed_auto"]
        row = {
            "photo_id": p["id"],
            "name": p.get("original_name", ""),
            "auto": p["auto_in_roi"],
            "final": p["count"],
            "reference": p.get("reference_count"),
            "removed_auto": p["removed_auto"],
            "manual_added": p["manual_added"],
            # Estimativas a partir das correções manuais:
            "precision": (auto_tp / p["auto_in_roi"]) if p["auto_in_roi"] else None,
            "recall": (auto_tp / p["count"]) if p["count"] else None,
        }
        rows.append(row)

    def stats(key: str) -> dict[str, Any] | None:
        return count_metrics([(r[key], r["reference"]) for r in rows if r["reference"] is not None])

    with_corr = [r for r in rows if r["auto"]]
    tp = sum(r["auto"] - r["removed_auto"] for r in with_corr)
    return {
        "rows": rows,
        "auto_vs_reference": stats("auto"),
        "final_vs_reference": stats("final"),
        "corrections": {
            "auto_total": sum(r["auto"] for r in rows),
            "removed_auto": sum(r["removed_auto"] for r in rows),
            "manual_added": sum(r["manual_added"] for r in rows),
            "precision": (tp / sum(r["auto"] for r in with_corr)) if with_corr else None,
            "recall": (tp / (tp + sum(r["manual_added"] for r in rows)))
            if (tp + sum(r["manual_added"] for r in rows))
            else None,
        },
    }
