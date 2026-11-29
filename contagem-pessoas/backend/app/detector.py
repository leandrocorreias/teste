"""Detecção de pessoas / cabeças com YOLO (Ultralytics) + inferência fatiada SAHI.

Nenhum resultado é simulado: se os pesos do modelo não existirem, uma
exceção `ModelUnavailable` é levantada e a API responde 503.
Não há reconhecimento facial: os modelos apenas localizam caixas de
"pessoa" ou "cabeça", sem extrair identidade.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PIL import Image

from .config import settings
from .geometry import Box, Candidate, is_slice_fragment, merge_detections

log = logging.getLogger(__name__)

# Pesos oficiais que o Ultralytics sabe baixar automaticamente (GitHub releases).
_ULTRALYTICS_ASSETS_PREFIXES = ("yolo11", "yolov8", "yolov9", "yolov10", "yolo12")


class ModelUnavailable(RuntimeError):
    pass


@dataclass
class DetectionParams:
    model: str = "person"  # "person" | "head"
    preset: str = "max"  # "max" | "balanced"
    confidence: float | None = None
    slice_size: int | None = None
    overlap: float | None = None
    full_image_pass: bool = True
    nms_iou: float = 0.5
    fragment_ios: float = 0.6

    def resolved(self) -> "DetectionParams":
        presets = {
            # Precisão máxima: fragmentos menores e maior sobreposição.
            "max": {"slice_size": 512, "overlap": 0.3},
            "balanced": {"slice_size": 800, "overlap": 0.2},
        }
        if self.preset not in presets:
            raise ValueError(f"preset inválido: {self.preset}")
        if self.model not in ("person", "head"):
            raise ValueError(f"modelo inválido: {self.model}")
        p = presets[self.preset]
        default_conf = 0.25 if self.model == "person" else 0.3
        return DetectionParams(
            model=self.model,
            preset=self.preset,
            confidence=self.confidence if self.confidence is not None else default_conf,
            slice_size=self.slice_size or p["slice_size"],
            overlap=self.overlap if self.overlap is not None else p["overlap"],
            full_image_pass=self.full_image_pass,
            nms_iou=self.nms_iou,
            fragment_ios=self.fragment_ios,
        )


@dataclass
class DetectionResult:
    boxes: list[Box]
    width: int
    height: int
    params: dict
    slices: int
    elapsed_ms: int
    raw_count: int
    weights: str
    device: str
    extra: dict = field(default_factory=dict)


def resolve_device() -> str:
    if settings.device != "auto":
        return settings.device
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda:0"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except Exception:  # pragma: no cover
        pass
    return "cpu"


def weights_path(kind: str) -> Path:
    name = settings.person_model if kind == "person" else settings.head_model
    p = Path(name)
    return p if p.is_absolute() else settings.models_dir / p


def ensure_weights(kind: str) -> Path:
    path = weights_path(kind)
    if path.exists():
        return path
    if kind == "person" and path.name.startswith(_ULTRALYTICS_ASSETS_PREFIXES):
        # Baixa os pesos oficiais do Ultralytics (GitHub releases).
        from ultralytics.utils.downloads import attempt_download_asset

        path.parent.mkdir(parents=True, exist_ok=True)
        downloaded = Path(attempt_download_asset(str(path)))
        if downloaded.exists():
            return downloaded
    raise ModelUnavailable(
        f"Pesos do modelo '{kind}' não encontrados em {path}. "
        + (
            "Treine ou obtenha um modelo YOLO de cabeças (ver scripts/train_head_model.py) "
            "e configure HEAD_MODEL."
            if kind == "head"
            else "Verifique PERSON_MODEL / MODELS_DIR."
        )
    )


def ensure_available(kind: str, check_weights: bool = True) -> None:
    """Falha rápido (antes de enfileirar) se o modelo não puder ser usado."""
    if kind in _models or not check_weights:
        return
    path = weights_path(kind)
    downloadable = kind == "person" and path.name.startswith(_ULTRALYTICS_ASSETS_PREFIXES)
    if not path.exists() and not downloadable:
        ensure_weights(kind)  # levanta ModelUnavailable com mensagem explicativa


def model_status() -> list[dict]:
    out = []
    for kind, label in (("person", "Pessoas (corpo inteiro)"), ("head", "Cabeças (especializado)")):
        path = weights_path(kind)
        downloadable = kind == "person" and path.name.startswith(_ULTRALYTICS_ASSETS_PREFIXES)
        out.append(
            {
                "id": kind,
                "label": label,
                "weights": path.name,
                "available": path.exists() or downloadable,
                "loaded": kind in _models,
            }
        )
    return out


_models: dict[str, object] = {}
_load_lock = threading.Lock()
# Uma inferência por vez: prioriza estabilidade de memória e precisão.
_infer_lock = threading.Lock()


def _get_model(kind: str):
    with _load_lock:
        if kind in _models:
            return _models[kind]
        from sahi import AutoDetectionModel

        path = ensure_weights(kind)
        device = resolve_device()
        log.info("Carregando modelo %s (%s) em %s", kind, path, device)
        model = AutoDetectionModel.from_pretrained(
            model_type="ultralytics",
            model_path=str(path),
            confidence_threshold=0.05,
            device=device,
        )
        _models[kind] = model
        return model


def _class_filter(kind: str) -> list[int] | None:
    return settings.person_class_ids if kind == "person" else settings.head_class_ids


def _predict(model, array, shift: tuple[int, int], full_shape: tuple[int, int]) -> list:
    from sahi.predict import get_prediction

    result = get_prediction(
        array,
        model,
        shift_amount=[shift[0], shift[1]],
        full_shape=[full_shape[0], full_shape[1]],
        verbose=0,
    )
    return [op.get_shifted_object_prediction() for op in result.object_prediction_list]


def detect(image: Image.Image, params: DetectionParams) -> DetectionResult:
    """Executa a detecção na imagem (já orientada, RGB, resolução original).

    Inferência por fragmentos (SAHI): a foto em resolução original é dividida
    em fragmentos sobrepostos; cada fragmento é inferido na resolução nativa
    do modelo, o que recupera pessoas pequenas/distantes. Uma passada adicional
    na imagem inteira recupera pessoas grandes, próximas à câmera.
    """
    import numpy as np
    from sahi.slicing import get_slice_bboxes

    p = params.resolved()
    model = _get_model(p.model)
    width, height = image.size
    classes = _class_filter(p.model)
    array = np.asarray(image)

    slices = get_slice_bboxes(
        image_height=height,
        image_width=width,
        slice_height=p.slice_size,
        slice_width=p.slice_size,
        overlap_height_ratio=p.overlap,
        overlap_width_ratio=p.overlap,
    )

    def to_box(op) -> Box | None:
        if classes is not None and op.category.id not in classes:
            return None
        if op.score.value < p.confidence:
            return None
        b = op.bbox
        box = Box(
            max(0.0, float(b.minx)),
            max(0.0, float(b.miny)),
            min(float(width), float(b.maxx)),
            min(float(height), float(b.maxy)),
            float(op.score.value),
        )
        return box if box.area > 0 else None

    candidates: list[Candidate] = []
    t0 = time.perf_counter()
    with _infer_lock:
        model.confidence_threshold = p.confidence
        for sx1, sy1, sx2, sy2 in slices:
            crop = array[sy1:sy2, sx1:sx2]
            for op in _predict(model, crop, (sx1, sy1), (height, width)):
                box = to_box(op)
                if box:
                    frag = is_slice_fragment(box, (sx1, sy1, sx2, sy2), width, height)
                    candidates.append(Candidate(box, frag))
        if p.full_image_pass and len(slices) > 1:
            for op in _predict(model, array, (0, 0), (height, width)):
                box = to_box(op)
                if box:
                    candidates.append(Candidate(box, False))
    elapsed = int((time.perf_counter() - t0) * 1000)

    boxes = merge_detections(candidates, nms_iou=p.nms_iou, contain_ios=p.fragment_ios)

    return DetectionResult(
        boxes=boxes,
        width=width,
        height=height,
        params=asdict(p),
        slices=len(slices),
        elapsed_ms=elapsed,
        raw_count=len(candidates),
        weights=weights_path(p.model).name,
        device=resolve_device(),
    )
