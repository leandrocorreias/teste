"""Baixa os pesos oficiais do YOLO de pessoas para MODELS_DIR (usado no build Docker)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.detector import ensure_weights  # noqa: E402

if __name__ == "__main__":
    print("Pesos de pessoas:", ensure_weights("person"))
