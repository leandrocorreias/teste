"""Teste de precisão contra contagem manual de referência.

Uso:
    python -m evaluation.evaluate --dataset evaluation/dataset \
        --model person --preset max --max-mape 0.10 --out resultados.json

O diretório do dataset deve conter as fotos e um `reference.csv` com
cabeçalho `arquivo;contagem_manual[;observacao]`. A contagem manual deve ser
feita por uma pessoa, olhando a foto em resolução original, de forma
independente do sistema. Compare diferentes modelos/presets rodando o script
várias vezes (ex.: --model head, --preset balanced).

Sai com código 1 se os limites --max-mae / --max-mape forem excedidos,
permitindo uso em CI.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from PIL import Image, ImageOps

from app import detector as det
from app.metrics import count_metrics


def load_reference(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=";,\t")
    rows = []
    for row in csv.DictReader(text.splitlines(), dialect=dialect):
        if not row.get("arquivo"):
            continue
        rows.append(
            {
                "arquivo": row["arquivo"].strip(),
                "contagem_manual": int(row["contagem_manual"]),
                "observacao": (row.get("observacao") or "").strip(),
            }
        )
    return rows


def evaluate(dataset: Path, params: det.DetectionParams, annotate_dir: Path | None = None) -> dict:
    reference = load_reference(dataset / "reference.csv")
    results = []
    for ref in reference:
        img_path = dataset / ref["arquivo"]
        img = ImageOps.exif_transpose(Image.open(img_path)).convert("RGB")
        r = det.detect(img, params)
        pred = len(r.boxes)
        results.append(
            {
                "arquivo": ref["arquivo"],
                "referencia": ref["contagem_manual"],
                "previsto": pred,
                "erro": pred - ref["contagem_manual"],
                "largura": r.width,
                "altura": r.height,
                "fragmentos": r.slices,
                "tempo_ms": r.elapsed_ms,
            }
        )
        print(
            f"{ref['arquivo']:<40} ref={ref['contagem_manual']:>4} prev={pred:>4} "
            f"erro={pred - ref['contagem_manual']:+4d} ({r.width}x{r.height}, {r.slices} frag., {r.elapsed_ms} ms)",
            flush=True,
        )
        if annotate_dir:
            from PIL import ImageDraw

            annotate_dir.mkdir(parents=True, exist_ok=True)
            draw = ImageDraw.Draw(img)
            for i, b in enumerate(sorted(r.boxes, key=lambda b: (b.y1, b.x1)), 1):
                draw.rectangle((b.x1, b.y1, b.x2, b.y2), outline=(0, 255, 0), width=3)
                draw.text((b.x1 + 4, b.y1 + 2), str(i), fill=(255, 255, 0))
            img.save(annotate_dir / f"{Path(ref['arquivo']).stem}_anotada.jpg", quality=90)
    metrics = count_metrics([(r["previsto"], r["referencia"]) for r in results])
    return {"params": params.resolved().__dict__, "resultados": results, "metricas": metrics}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", type=Path, required=True)
    ap.add_argument("--model", default="person", choices=["person", "head"])
    ap.add_argument("--preset", default="max", choices=["max", "balanced"])
    ap.add_argument("--confidence", type=float, default=None)
    ap.add_argument("--max-mae", type=float, default=None)
    ap.add_argument("--max-mape", type=float, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--annotate", type=Path, default=None, help="pasta para salvar imagens anotadas")
    args = ap.parse_args(argv)

    params = det.DetectionParams(model=args.model, preset=args.preset, confidence=args.confidence)
    report = evaluate(args.dataset, params, args.annotate)
    m = report["metricas"]
    print("\n== Métricas ==")
    if m:
        print(
            f"n={m['n']}  MAE={m['mae']:.2f}  RMSE={m['rmse']:.2f}  viés={m['bias']:+.2f}  "
            f"MAPE={(m['mape'] or 0) * 100:.1f}%  exatas={m['exact'] * 100:.0f}%  "
            f"total prev/ref={m['total_pred']}/{m['total_ref']}"
        )
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    failed = False
    if m and args.max_mae is not None and m["mae"] > args.max_mae:
        print(f"FALHA: MAE {m['mae']:.2f} > {args.max_mae}")
        failed = True
    if m and args.max_mape is not None and m["mape"] is not None and m["mape"] > args.max_mape:
        print(f"FALHA: MAPE {m['mape'] * 100:.1f}% > {args.max_mape * 100:.1f}%")
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
