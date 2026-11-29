"""Funções geométricas puras: sobreposição de caixas, supressão de duplicatas,
pertinência a polígonos (setores) e numeração estável das marcações."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence


@dataclass(frozen=True)
class Box:
    x1: float
    y1: float
    x2: float
    y2: float
    score: float = 1.0

    @property
    def w(self) -> float:
        return max(0.0, self.x2 - self.x1)

    @property
    def h(self) -> float:
        return max(0.0, self.y2 - self.y1)

    @property
    def area(self) -> float:
        return self.w * self.h

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0)


def intersection(a: Box, b: Box) -> float:
    iw = min(a.x2, b.x2) - max(a.x1, b.x1)
    ih = min(a.y2, b.y2) - max(a.y1, b.y1)
    if iw <= 0 or ih <= 0:
        return 0.0
    return iw * ih


def iou(a: Box, b: Box) -> float:
    inter = intersection(a, b)
    union = a.area + b.area - inter
    return inter / union if union > 0 else 0.0


def ios(a: Box, b: Box) -> float:
    """Intersection over Smaller: quanto da menor caixa está dentro da outra."""
    inter = intersection(a, b)
    smaller = min(a.area, b.area)
    return inter / smaller if smaller > 0 else 0.0


def nms(boxes: Sequence[Box], iou_threshold: float) -> list[Box]:
    """NMS clássico por IoU (mantém a de maior confiança)."""
    kept: list[Box] = []
    for box in sorted(boxes, key=lambda b: b.score, reverse=True):
        if all(iou(box, k) < iou_threshold for k in kept):
            kept.append(box)
    return kept


def is_slice_fragment(
    box: Box, slice_box: Sequence[float], width: int, height: int, tol: float = 3.0
) -> bool:
    """True se a caixa toca uma borda do fragmento que é INTERNA à imagem,
    ou seja, a pessoa provavelmente foi truncada pelo corte do fragmento."""
    sx1, sy1, sx2, sy2 = slice_box
    return (
        (sx1 > 0 and box.x1 - sx1 <= tol)
        or (sy1 > 0 and box.y1 - sy1 <= tol)
        or (sx2 < width and sx2 - box.x2 <= tol)
        or (sy2 < height and sy2 - box.y2 <= tol)
    )


@dataclass(frozen=True)
class Candidate:
    box: Box
    fragment: bool


def merge_detections(
    candidates: Sequence[Candidate], nms_iou: float = 0.5, contain_ios: float = 0.6
) -> list[Box]:
    """Funde detecções vindas de vários fragmentos + passada na imagem inteira.

    1. Detecções completas (não truncadas) passam por NMS por IoU.
    2. Detecções truncadas (fragmentos) são descartadas quando estão contidas
       (IoS >= contain_ios) numa detecção maior já aceita — é a mesma pessoa
       cortada pela borda do fragmento. Caso contrário, passam pelo mesmo NMS.

    Detecções completas pequenas contidas em caixas grandes NÃO são removidas
    pelo critério de contenção, preservando pessoas parcialmente ocluídas.
    """
    whole = [c.box for c in candidates if not c.fragment]
    frags = sorted((c.box for c in candidates if c.fragment), key=lambda b: b.area, reverse=True)
    kept = nms(whole, nms_iou)
    for f in frags:
        if any(k.area >= f.area and ios(f, k) >= contain_ios for k in kept):
            continue
        if any(iou(f, k) >= nms_iou for k in kept):
            continue
        kept.append(f)
    return kept


def point_in_polygon(x: float, y: float, polygon: Sequence[Sequence[float]]) -> bool:
    """Ray casting. Polígono como lista de [x, y]."""
    n = len(polygon)
    if n < 3:
        return True
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i][0], polygon[i][1]
        xj, yj = polygon[j][0], polygon[j][1]
        if (yi > y) != (yj > y):
            x_cross = (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi
            if x < x_cross:
                inside = not inside
        j = i
    return inside


def numbering_order(points: Sequence[tuple[int, float, float]], row_height: float = 0.04) -> list[int]:
    """Ordena marcações em leitura (faixas horizontais de cima para baixo,
    esquerda para direita) e devolve os ids na ordem de numeração.
    `points` = [(id, x_norm, y_norm)]."""
    return [
        pid
        for pid, _, _ in sorted(points, key=lambda p: (int(p[2] / row_height), p[1], p[0]))
    ]
