"""Testes de precisão com inferência REAL (YOLO + SAHI) contra contagem manual
de referência. Pulados se os pesos do modelo não estiverem disponíveis.

Para validar em fotos reais de praças de alimentação, use
`python -m evaluation.evaluate --dataset <pasta>` (ver evaluation/dataset/README.md)
ou defina ACCURACY_DATASET=<pasta> para incluí-las neste teste.
"""
import os
from pathlib import Path

import pytest
from PIL import Image

from app import detector as det
from app.metrics import count_metrics
from evaluation.evaluate import evaluate, load_reference

DATA = Path(__file__).parent / "data"

pytestmark = [
    pytest.mark.model,
    pytest.mark.skipif(not det.weights_path("person").exists(), reason="pesos YOLO de pessoas ausentes"),
]


def test_reference_images_exact_count():
    report = evaluate(DATA, det.DetectionParams(model="person", preset="max"))
    for r in report["resultados"]:
        assert r["erro"] == 0, r
    assert report["metricas"]["mae"] == 0


def test_mosaic_high_resolution_slicing():
    """Mosaico 3x3 (2430x3240) da foto de referência: 36 pessoas, muitas
    cortadas por bordas de fragmentos. Verifica recuperação e ausência de
    duplicatas (contagem nunca acima da referência)."""
    tile = Image.open(DATA / "bus.jpg").convert("RGB")
    w, h = tile.size
    mosaic = Image.new("RGB", (w * 3, h * 3))
    for i in range(3):
        for j in range(3):
            mosaic.paste(tile, (i * w, j * h))
    reference = 4 * 9
    r = det.detect(mosaic, det.DetectionParams(model="person", preset="max"))
    count = len(r.boxes)
    assert r.slices > 9
    assert count <= reference, "duplicatas não suprimidas"
    assert abs(count - reference) / reference <= 0.05, count


@pytest.mark.skipif(not os.environ.get("ACCURACY_DATASET"), reason="ACCURACY_DATASET não definido")
def test_external_dataset():
    dataset = Path(os.environ["ACCURACY_DATASET"])
    max_mape = float(os.environ.get("ACCURACY_MAX_MAPE", "0.10"))
    report = evaluate(dataset, det.DetectionParams(model=os.environ.get("ACCURACY_MODEL", "person")))
    assert len(report["resultados"]) == len(load_reference(dataset / "reference.csv"))
    m = count_metrics([(r["previsto"], r["referencia"]) for r in report["resultados"]])
    assert m["mape"] is not None and m["mape"] <= max_mape, m
