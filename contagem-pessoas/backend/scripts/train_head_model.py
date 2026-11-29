"""Treina o modelo YOLO especializado em CABEÇAS humanas (detecção, sem identificação).

Cabeças continuam visíveis quando o corpo está oculto por mesas, cadeiras e
outras pessoas — situação típica de praças de alimentação. Por isso o modelo
de cabeças tende a ser mais preciso em ambientes lotados.

Datasets públicos recomendados (verifique as licenças antes de usar):
  * SCUT-HEAD (anotações Pascal VOC, classe "person" = cabeça)
  * CrowdHuman (anotações "hbox" = cabeça)
  * Fotos próprias de praças de alimentação anotadas (recomendado para ajuste fino)

Passos:
  1. Converter anotações VOC para o formato YOLO:
       python scripts/train_head_model.py convert-voc --voc-root SCUT_HEAD_Part_B --out datasets/heads
  2. Treinar (GPU recomendada):
       python scripts/train_head_model.py train --data datasets/heads/data.yaml --epochs 100
  3. Copiar o melhor peso para models/head.pt (ou definir HEAD_MODEL):
       cp runs/detect/head/weights/best.pt models/head.pt
  4. Validar com contagens manuais:
       python -m evaluation.evaluate --dataset evaluation/dataset --model head
"""
from __future__ import annotations

import argparse
import random
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path


def convert_voc(voc_root: Path, out: Path, val_ratio: float = 0.1, seed: int = 0) -> Path:
    ann_dir = voc_root / "Annotations"
    img_dir = voc_root / "JPEGImages"
    xmls = sorted(ann_dir.glob("*.xml"))
    if not xmls:
        raise SystemExit(f"Nenhuma anotação em {ann_dir}")
    random.Random(seed).shuffle(xmls)
    n_val = max(1, int(len(xmls) * val_ratio))
    for split, items in (("val", xmls[:n_val]), ("train", xmls[n_val:])):
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)
        for xml in items:
            root = ET.parse(xml).getroot()
            fname = root.findtext("filename") or f"{xml.stem}.jpg"
            size = root.find("size")
            w = float(size.findtext("width"))
            h = float(size.findtext("height"))
            lines = []
            for obj in root.iter("object"):
                bb = obj.find("bndbox")
                if bb is None:
                    continue
                x1, y1, x2, y2 = (float(bb.findtext(k)) for k in ("xmin", "ymin", "xmax", "ymax"))
                if x2 <= x1 or y2 <= y1 or w <= 0 or h <= 0:
                    continue
                cx, cy = (x1 + x2) / 2 / w, (y1 + y2) / 2 / h
                lines.append(f"0 {cx:.6f} {cy:.6f} {(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}")
            src = img_dir / fname
            if not src.exists():
                continue
            shutil.copy2(src, out / "images" / split / src.name)
            (out / "labels" / split / f"{src.stem}.txt").write_text("\n".join(lines))
    data_yaml = out / "data.yaml"
    data_yaml.write_text(
        f"path: {out.resolve()}\ntrain: images/train\nval: images/val\nnames:\n  0: head\n"
    )
    print(f"Dataset YOLO criado em {out} ({len(xmls)} imagens)")
    return data_yaml


def train(data: Path, base: str, epochs: int, imgsz: int, batch: int, device: str | None) -> None:
    from ultralytics import YOLO

    model = YOLO(base)
    model.train(
        data=str(data),
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        device=device,
        name="head",
        exist_ok=True,
        # Cabeças pequenas: mosaic e escala ajudam; sem flips verticais.
        mosaic=1.0,
        scale=0.5,
        fliplr=0.5,
        close_mosaic=10,
    )
    metrics = model.val()
    print("mAP50-95:", metrics.box.map, "mAP50:", metrics.box.map50)
    print("Copie runs/detect/head/weights/best.pt para models/head.pt")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("convert-voc")
    c.add_argument("--voc-root", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--val-ratio", type=float, default=0.1)
    t = sub.add_parser("train")
    t.add_argument("--data", type=Path, required=True)
    t.add_argument("--base", default="yolo11l.pt", help="pesos iniciais (transfer learning)")
    t.add_argument("--epochs", type=int, default=100)
    t.add_argument("--imgsz", type=int, default=640, help="use o mesmo tamanho dos fragmentos SAHI")
    t.add_argument("--batch", type=int, default=16)
    t.add_argument("--device", default=None)
    args = ap.parse_args()
    if args.cmd == "convert-voc":
        convert_voc(args.voc_root, args.out, args.val_ratio)
    else:
        train(args.data, args.base, args.epochs, args.imgsz, args.batch, args.device)


if __name__ == "__main__":
    main()
