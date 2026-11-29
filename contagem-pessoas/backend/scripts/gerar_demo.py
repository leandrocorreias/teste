"""Gera os dados da demonstração (frontend com VITE_DEMO=1) a partir de detecções REAIS.

Roda o YOLO + SAHI de verdade sobre as fotos de exemplo e grava o resultado
em <saida>/seed.json, junto com as fotos. A demonstração só reapresenta esses
resultados gravados; ela não detecta fotos novas.

    python scripts/gerar_demo.py --saida ../frontend/dist-demo
"""
import argparse
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "tests" / "data"
PHOTO_KEYS = ["id", "sector_id", "original_name", "width", "height", "taken_at", "counted", "roi",
              "reference_count", "status", "error", "detection_meta", "auto_count", "created_at"]
MARK_KEYS = ["id", "x", "y", "x1", "y1", "x2", "y2", "score", "source", "removed", "created_at"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", type=Path, required=True)
    out = ap.parse_args().saida
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(DATA / "bus.jpg", out / "bus.jpg")
    shutil.copy(DATA / "zidane.jpg", out / "zidane.jpg")
    tile = Image.open(DATA / "bus.jpg").convert("RGB")
    w, h = tile.size
    mosaic = Image.new("RGB", (w * 3, h * 3))
    for i in range(3):
        for j in range(3):
            mosaic.paste(tile, (i * w, j * h))
    mosaic.save(out / "mosaico.jpg", quality=88)

    with TemporaryDirectory() as tmp:
        c = TestClient(create_app(Settings(data_dir=Path(tmp), static_dir=Path(tmp) / "x")))
        s = c.post("/api/surveys", json={"name": "Praça de exemplo", "location": "Fotos de demonstração",
                                         "sectors": ["Setor A", "Setor B", "Setor C"]}).json()
        sid, secs = s["survey"]["id"], [x["id"] for x in s["sectors"]]
        photos = []
        # Contagens manuais de referência: 4 e 2 (ver tests/data/reference.csv); mosaico 3x3 = 36.
        for name, sec, ref in [("bus.jpg", secs[0], 4), ("zidane.jpg", secs[1], 2), ("mosaico.jpg", secs[2], 36)]:
            with open(out / name, "rb") as f:
                p = c.post(f"/api/surveys/{sid}/photos", files={"file": (name, f, "image/jpeg")},
                           data={"sector_id": str(sec)}).json()
            p = c.post(f"/api/photos/{p['id']}/detect?wait=true", json={"model": "person", "preset": "max"}).json()
            p = c.patch(f"/api/photos/{p['id']}", json={"reference_count": ref}).json()
            print(f"{name}: {p['count']} detectadas (referência manual {ref})")
            photos.append({k: p[k] for k in PHOTO_KEYS} | {"file": name,
                          "marks": [{k: m[k] for k in MARK_KEYS} for m in p["marks"]]})
        d = c.get(f"/api/surveys/{sid}").json()
        seed = {"survey": d["survey"],
                "sectors": [{k: x[k] for k in ["id", "name", "position", "created_at"]} for x in d["sectors"]],
                "photos": photos}
    (out / "seed.json").write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
