import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.detector import DetectionResult
from app.geometry import Box
from app.main import create_app


class StubDetector:
    """Dublê de teste da função de detecção (usado APENAS nos testes de API,
    para validar regras de negócio de forma determinística). A aplicação
    real sempre usa o YOLO; a precisão real é medida em test_accuracy.py."""

    def __init__(self):
        self.boxes = [
            Box(10, 10, 30, 60, 0.9),
            Box(70, 10, 90, 60, 0.8),
            Box(10, 70, 30, 95, 0.7),
        ]
        self.calls = []

    def __call__(self, image, params):
        self.calls.append(params)
        w, h = image.size
        sx, sy = w / 100, h / 100
        boxes = [Box(b.x1 * sx, b.y1 * sy, b.x2 * sx, b.y2 * sy, b.score) for b in self.boxes]
        return DetectionResult(
            boxes=boxes, width=w, height=h, params=params.resolved().__dict__,
            slices=1, elapsed_ms=1, raw_count=len(boxes), weights="stub", device="cpu",
        )


@pytest.fixture
def cfg(tmp_path):
    return Settings(
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        static_dir=tmp_path / "nostatic",
        head_model="head.pt",
    )


@pytest.fixture
def stub():
    return StubDetector()


@pytest.fixture
def client(cfg, stub):
    return TestClient(create_app(cfg, detect_fn=stub))


def jpeg_bytes(size=(400, 300), color=(120, 120, 120), exif_orientation=None):
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        img.save(buf, "JPEG", exif=exif)
    else:
        img.save(buf, "JPEG")
    return buf.getvalue()
