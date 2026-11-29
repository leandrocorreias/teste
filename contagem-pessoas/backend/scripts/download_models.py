"""Baixa os pesos oficiais do YOLO de pessoas para MODELS_DIR (usado no build Docker)."""
from app.detector import ensure_weights

if __name__ == "__main__":
    print("Pesos de pessoas:", ensure_weights("person"))
