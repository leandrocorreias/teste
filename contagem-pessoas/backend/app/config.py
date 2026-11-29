"""Configuração via variáveis de ambiente."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser().resolve() if value else default


def _env_ints(name: str) -> list[int] | None:
    value = os.environ.get(name, "").strip()
    if not value:
        return None
    return [int(v) for v in value.split(",") if v.strip()]


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: _env_path("DATA_DIR", BASE_DIR / "data"))
    models_dir: Path = field(default_factory=lambda: _env_path("MODELS_DIR", BASE_DIR / "models"))
    # Modelo de pessoas: por padrão o maior YOLO11 (x), priorizando precisão.
    person_model: str = field(default_factory=lambda: os.environ.get("PERSON_MODEL", "yolo11x.pt"))
    # Classe COCO "person" = 0
    person_class_ids: list[int] = field(default_factory=lambda: _env_ints("PERSON_CLASS_IDS") or [0])
    # Modelo especializado em cabeças (pesos YOLO treinados p.ex. em SCUT-HEAD/CrowdHuman).
    head_model: str = field(default_factory=lambda: os.environ.get("HEAD_MODEL", "head.pt"))
    # None = todas as classes do modelo de cabeças
    head_class_ids: list[int] | None = field(default_factory=lambda: _env_ints("HEAD_CLASS_IDS"))
    device: str = field(default_factory=lambda: os.environ.get("DEVICE", "auto"))
    static_dir: Path = field(
        default_factory=lambda: _env_path("STATIC_DIR", BASE_DIR.parent / "frontend" / "dist")
    )
    cors_origins: list[str] = field(
        default_factory=lambda: [
            o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()
        ]
    )
    # Código de acesso (vazio = sem proteção). Recomendado em servidor público.
    access_code: str = field(default_factory=lambda: os.environ.get("ACCESS_CODE", "").strip())
    max_upload_mb: int = field(default_factory=lambda: int(os.environ.get("MAX_UPLOAD_MB", "60")))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "contagem.sqlite3"

    @property
    def images_dir(self) -> Path:
        return self.data_dir / "images"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
