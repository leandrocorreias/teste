"""Métricas de erro de contagem em relação a uma contagem manual de referência."""
from __future__ import annotations

import math
from typing import Any, Sequence


def count_metrics(pairs: Sequence[tuple[int, int]]) -> dict[str, Any] | None:
    """`pairs` = [(contagem_prevista, contagem_manual_referencia)]."""
    if not pairs:
        return None
    errs = [pred - ref for pred, ref in pairs]
    ape = [abs(pred - ref) / ref for pred, ref in pairs if ref > 0]
    sum_pred = sum(pred for pred, _ in pairs)
    sum_ref = sum(ref for _, ref in pairs)
    return {
        "n": len(pairs),
        "mae": sum(abs(e) for e in errs) / len(errs),
        "rmse": math.sqrt(sum(e * e for e in errs) / len(errs)),
        "bias": sum(errs) / len(errs),
        "mape": (sum(ape) / len(ape)) if ape else None,
        "exact": sum(1 for e in errs if e == 0) / len(errs),
        "total_pred": sum_pred,
        "total_ref": sum_ref,
        "total_accuracy": (1 - abs(sum_pred - sum_ref) / sum_ref) if sum_ref else None,
    }
