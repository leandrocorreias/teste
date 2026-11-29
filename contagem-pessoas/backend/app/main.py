"""API FastAPI da contagem de pessoas."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import logging
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import ExifTags, Image, ImageOps
from pydantic import BaseModel, Field, field_validator

from . import detector as det
from . import report
from .config import Settings, settings as default_settings
from .db import Database, now
from .service import consolidate, photo_summary

try:  # Suporte a HEIC/HEIF (iPhone)
    from pillow_heif import register_heif_opener

    register_heif_opener()
except Exception:  # pragma: no cover
    pass

Image.MAX_IMAGE_PIXELS = 250_000_000
log = logging.getLogger("contagem")


# ---------- Schemas ----------
class SurveyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    location: str = ""
    notes: str = ""
    sectors: list[str] = Field(default_factory=lambda: ["Setor 1"])


class SurveyPatch(BaseModel):
    name: str | None = None
    location: str | None = None
    notes: str | None = None


class SectorIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class SectorPatch(BaseModel):
    name: str | None = None
    position: int | None = None


class PhotoPatch(BaseModel):
    sector_id: int | None = None
    clear_sector: bool = False
    counted: bool | None = None
    roi: list[list[float]] | None = None
    clear_roi: bool = False
    reference_count: int | None = Field(default=None, ge=0)
    clear_reference: bool = False

    @field_validator("roi")
    @classmethod
    def _roi(cls, v):
        if v is None:
            return v
        if len(v) < 3 or any(len(p) != 2 or not (0 <= p[0] <= 1 and 0 <= p[1] <= 1) for p in v):
            raise ValueError("ROI deve ter ≥3 pontos normalizados em [0,1]")
        return v


class DetectIn(BaseModel):
    model: str = "person"
    preset: str = "max"
    confidence: float | None = Field(default=None, ge=0.01, le=0.99)


class LoginIn(BaseModel):
    code: str = Field(max_length=200)


class MarkIn(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


def _exif_datetime(img: Image.Image) -> str | None:
    try:
        exif = img.getexif()
        sub = exif.get_ifd(ExifTags.IFD.Exif)
        value = sub.get(ExifTags.Base.DateTimeOriginal) or exif.get(ExifTags.Base.DateTime)
        return str(value) if value else None
    except Exception:
        return None


def create_app(
    cfg: Settings | None = None,
    detect_fn: Callable[[Image.Image, det.DetectionParams], det.DetectionResult] | None = None,
) -> FastAPI:
    cfg = cfg or default_settings
    cfg.ensure_dirs()
    db = Database(cfg.db_path)
    run_detection = detect_fn or det.detect

    # Detecções que estavam em andamento quando o servidor parou não vão terminar.
    db.execute(
        "UPDATE photos SET status = 'error', error = 'Processamento interrompido; detecte novamente.' "
        "WHERE status = 'processing'"
    )
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="detect")

    app = FastAPI(title="Contagem de Pessoas", version="1.0.0")
    app.state.db = db
    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # ---------- helpers ----------
    def get_survey(survey_id: int) -> dict[str, Any]:
        s = db.one("SELECT * FROM surveys WHERE id = ?", (survey_id,))
        if not s:
            raise HTTPException(404, "Contagem não encontrada")
        return s

    def get_photo(photo_id: int) -> dict[str, Any]:
        p = db.one("SELECT * FROM photos WHERE id = ?", (photo_id,))
        if not p:
            raise HTTPException(404, "Foto não encontrada")
        return p

    def touch(survey_id: int) -> None:
        db.execute("UPDATE surveys SET updated_at = ? WHERE id = ?", (now(), survey_id))

    def photo_out(photo_id: int) -> dict[str, Any]:
        return photo_summary(db, get_photo(photo_id), with_marks=True)

    # ---------- código de acesso ----------
    cookie_name = "contagem_acesso"
    expected_token = (
        hashlib.sha256(f"contagem:{cfg.access_code}".encode()).hexdigest() if cfg.access_code else None
    )
    open_paths = {"/api/health", "/api/login", "/api/auth"}

    @app.middleware("http")
    async def require_access(request: Request, call_next):
        path = request.url.path
        if expected_token and path.startswith("/api/") and path not in open_paths:
            token = request.cookies.get(cookie_name, "")
            if not hmac.compare_digest(token, expected_token):
                return JSONResponse({"detail": "Código de acesso necessário"}, status_code=401)
        return await call_next(request)

    @app.get("/api/auth")
    def auth_status(request: Request):
        ok = not expected_token or hmac.compare_digest(request.cookies.get(cookie_name, ""), expected_token)
        return {"required": bool(expected_token), "ok": ok}

    @app.post("/api/login")
    def login(body: LoginIn, request: Request):
        if not expected_token:
            return {"ok": True}
        if not hmac.compare_digest(body.code.strip(), cfg.access_code):
            raise HTTPException(401, "Código incorreto")
        resp = JSONResponse({"ok": True})
        resp.set_cookie(
            cookie_name,
            expected_token,
            max_age=400 * 24 * 3600,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https",
        )
        return resp

    # ---------- básicos ----------
    @app.get("/api/health")
    def health():
        return {"ok": True, "device": det.resolve_device()}

    @app.get("/api/models")
    def models():
        return det.model_status()

    # ---------- contagens ----------
    @app.get("/api/surveys")
    def list_surveys():
        out = []
        for s in db.query("SELECT * FROM surveys ORDER BY updated_at DESC"):
            c = consolidate(db, s["id"])
            out.append(
                {
                    **s,
                    "total": c["total"],
                    "complete": c["complete"],
                    "photos": len(c["photos"]),
                    "sectors": len(c["sectors"]),
                }
            )
        return out

    @app.post("/api/surveys", status_code=201)
    def create_survey(body: SurveyIn):
        ts = now()
        with db.tx() as c:
            sid = c.execute(
                "INSERT INTO surveys(name, location, notes, created_at, updated_at) VALUES (?,?,?,?,?)",
                (body.name.strip(), body.location.strip(), body.notes, ts, ts),
            ).lastrowid
            for i, name in enumerate(body.sectors):
                c.execute(
                    "INSERT INTO sectors(survey_id, name, position, created_at) VALUES (?,?,?,?)",
                    (sid, name.strip() or f"Setor {i + 1}", i, ts),
                )
        return consolidate(db, sid)

    @app.get("/api/surveys/{survey_id}")
    def survey_detail(survey_id: int):
        get_survey(survey_id)
        return consolidate(db, survey_id)

    @app.patch("/api/surveys/{survey_id}")
    def patch_survey(survey_id: int, body: SurveyPatch):
        get_survey(survey_id)
        for field in ("name", "location", "notes"):
            value = getattr(body, field)
            if value is not None:
                db.execute(f"UPDATE surveys SET {field} = ? WHERE id = ?", (value, survey_id))
        touch(survey_id)
        return consolidate(db, survey_id)

    @app.delete("/api/surveys/{survey_id}", status_code=204)
    def delete_survey(survey_id: int):
        get_survey(survey_id)
        for p in db.query("SELECT * FROM photos WHERE survey_id = ?", (survey_id,)):
            _delete_files(p)
        db.execute("DELETE FROM surveys WHERE id = ?", (survey_id,))
        return Response(status_code=204)

    # ---------- setores ----------
    @app.post("/api/surveys/{survey_id}/sectors", status_code=201)
    def add_sector(survey_id: int, body: SectorIn):
        get_survey(survey_id)
        pos = db.one(
            "SELECT COALESCE(MAX(position), -1) + 1 AS p FROM sectors WHERE survey_id = ?",
            (survey_id,),
        )["p"]
        db.execute(
            "INSERT INTO sectors(survey_id, name, position, created_at) VALUES (?,?,?,?)",
            (survey_id, body.name.strip(), pos, now()),
        )
        touch(survey_id)
        return consolidate(db, survey_id)

    @app.patch("/api/sectors/{sector_id}")
    def patch_sector(sector_id: int, body: SectorPatch):
        s = db.one("SELECT * FROM sectors WHERE id = ?", (sector_id,))
        if not s:
            raise HTTPException(404, "Setor não encontrado")
        if body.name is not None:
            db.execute("UPDATE sectors SET name = ? WHERE id = ?", (body.name.strip(), sector_id))
        if body.position is not None:
            db.execute("UPDATE sectors SET position = ? WHERE id = ?", (body.position, sector_id))
        touch(s["survey_id"])
        return consolidate(db, s["survey_id"])

    @app.delete("/api/sectors/{sector_id}")
    def delete_sector(sector_id: int):
        s = db.one("SELECT * FROM sectors WHERE id = ?", (sector_id,))
        if not s:
            raise HTTPException(404, "Setor não encontrado")
        with db.tx() as c:
            c.execute("UPDATE photos SET sector_id = NULL, counted = 0 WHERE sector_id = ?", (sector_id,))
            c.execute("DELETE FROM sectors WHERE id = ?", (sector_id,))
        touch(s["survey_id"])
        return consolidate(db, s["survey_id"])

    # ---------- fotos ----------
    @app.post("/api/surveys/{survey_id}/photos", status_code=201)
    async def upload_photo(
        survey_id: int,
        file: UploadFile = File(...),
        sector_id: int | None = Form(default=None),
    ):
        get_survey(survey_id)
        if sector_id is not None:
            sec = db.one("SELECT * FROM sectors WHERE id = ?", (sector_id,))
            if not sec or sec["survey_id"] != survey_id:
                raise HTTPException(400, "Setor inválido")
        data = await file.read()
        if len(data) > cfg.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"Arquivo maior que {cfg.max_upload_mb} MB")
        try:
            img = Image.open(io.BytesIO(data))
            img.load()
        except Exception:
            raise HTTPException(400, "Arquivo de imagem inválido ou formato não suportado")
        taken_at = _exif_datetime(img)
        # Orientação EXIF aplicada; resolução original preservada (sem redimensionar).
        oriented = ImageOps.exif_transpose(img).convert("RGB")
        key = uuid.uuid4().hex
        ext = Path(file.filename or "foto.jpg").suffix.lower()[:6] or ".jpg"
        original_file = f"{key}_original{ext}"
        display_file = f"{key}.jpg"
        (cfg.images_dir / original_file).write_bytes(data)  # bytes originais intactos
        oriented.save(cfg.images_dir / display_file, "JPEG", quality=95, subsampling=0)
        pid = db.execute(
            """INSERT INTO photos(survey_id, sector_id, original_name, original_file, display_file,
               width, height, taken_at, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                survey_id,
                sector_id,
                file.filename or "",
                original_file,
                display_file,
                oriented.width,
                oriented.height,
                taken_at,
                now(),
            ),
        )
        touch(survey_id)
        return photo_out(pid)

    def _run_detection(photo_id: int, params: det.DetectionParams) -> None:
        """Executa a detecção e grava as marcações. Erros ficam registrados na foto."""
        p = get_photo(photo_id)
        try:
            img = Image.open(cfg.images_dir / p["display_file"]).convert("RGB")
            result = run_detection(img, params)
        except Exception as e:
            if not isinstance(e, det.ModelUnavailable):
                log.exception("Falha na detecção")
            db.execute("UPDATE photos SET status = 'error', error = ? WHERE id = ?", (str(e), photo_id))
            raise
        w, h = result.width, result.height
        meta = {
            "params": result.params,
            "slices": result.slices,
            "elapsed_ms": result.elapsed_ms,
            "raw_count": result.raw_count,
            "weights": result.weights,
            "device": result.device,
        }
        ts = now()
        with db.tx() as c:
            # Nova detecção substitui as marcações automáticas; as manuais são mantidas.
            c.execute("DELETE FROM marks WHERE photo_id = ? AND source = 'auto'", (photo_id,))
            c.executemany(
                """INSERT INTO marks(photo_id, x, y, x1, y1, x2, y2, score, source, created_at)
                   VALUES (?,?,?,?,?,?,?,?,'auto',?)""",
                [
                    (photo_id, b.center[0] / w, b.center[1] / h, b.x1 / w, b.y1 / h,
                     b.x2 / w, b.y2 / h, b.score, ts)
                    for b in result.boxes
                ],
            )
            c.execute(
                "UPDATE photos SET status = 'done', error = NULL, auto_count = ?, detection_meta = ? WHERE id = ?",
                (len(result.boxes), json.dumps(meta), photo_id),
            )
        touch(p["survey_id"])

    def _background(photo_id: int, params: det.DetectionParams) -> None:
        try:
            _run_detection(photo_id, params)
        except Exception:
            pass  # já registrado na foto (status = 'error')

    @app.post("/api/photos/{photo_id}/detect")
    def detect_photo(photo_id: int, body: DetectIn, wait: bool = False):
        """Inicia a detecção. Por padrão roda em segundo plano e retorna logo com
        status 'processing' (o cliente consulta GET /api/photos/{id}); assim
        proxies/túneis com limite de tempo por requisição não interrompem fotos
        grandes. Com ?wait=true, responde só ao terminar."""
        get_photo(photo_id)
        try:
            params = det.DetectionParams(model=body.model, preset=body.preset, confidence=body.confidence)
            params.resolved()
        except ValueError as e:
            raise HTTPException(400, str(e))
        if not wait:
            try:
                det.ensure_available(params.model, run_detection is det.detect)
            except det.ModelUnavailable as e:
                db.execute("UPDATE photos SET status = 'error', error = ? WHERE id = ?", (str(e), photo_id))
                raise HTTPException(503, str(e))
        db.execute("UPDATE photos SET status = 'processing', error = NULL WHERE id = ?", (photo_id,))
        if wait:
            try:
                _run_detection(photo_id, params)
            except det.ModelUnavailable as e:
                raise HTTPException(503, str(e))
            except Exception as e:  # pragma: no cover
                raise HTTPException(500, f"Falha na detecção: {e}")
        else:
            executor.submit(_background, photo_id, params)
        return photo_out(photo_id)

    @app.get("/api/photos/{photo_id}")
    def get_photo_detail(photo_id: int):
        return photo_out(photo_id)

    @app.patch("/api/photos/{photo_id}")
    def patch_photo(photo_id: int, body: PhotoPatch):
        p = get_photo(photo_id)
        with db.tx() as c:
            if body.clear_sector:
                c.execute("UPDATE photos SET sector_id = NULL, counted = 0 WHERE id = ?", (photo_id,))
            elif body.sector_id is not None:
                sec = db.one("SELECT * FROM sectors WHERE id = ?", (body.sector_id,))
                if not sec or sec["survey_id"] != p["survey_id"]:
                    raise HTTPException(400, "Setor inválido")
                if sec["id"] != p["sector_id"]:
                    c.execute(
                        "UPDATE photos SET sector_id = ?, counted = 0 WHERE id = ?",
                        (body.sector_id, photo_id),
                    )
            if body.counted is not None:
                current = c.execute("SELECT sector_id FROM photos WHERE id = ?", (photo_id,)).fetchone()[0]
                if body.counted:
                    if current is None:
                        raise HTTPException(400, "Atribua a foto a um setor antes")
                    # Apenas UMA foto de referência por setor.
                    c.execute("UPDATE photos SET counted = 0 WHERE sector_id = ?", (current,))
                c.execute("UPDATE photos SET counted = ? WHERE id = ?", (int(body.counted), photo_id))
            if body.clear_roi:
                c.execute("UPDATE photos SET roi = NULL WHERE id = ?", (photo_id,))
            elif body.roi is not None:
                c.execute("UPDATE photos SET roi = ? WHERE id = ?", (json.dumps(body.roi), photo_id))
            if body.clear_reference:
                c.execute("UPDATE photos SET reference_count = NULL WHERE id = ?", (photo_id,))
            elif body.reference_count is not None:
                c.execute(
                    "UPDATE photos SET reference_count = ? WHERE id = ?", (body.reference_count, photo_id)
                )
        touch(p["survey_id"])
        return photo_out(photo_id)

    def _delete_files(p: dict[str, Any]) -> None:
        thumb = f"{Path(p['display_file']).stem}_thumb.jpg"
        for name in (p["original_file"], p["display_file"], thumb):
            try:
                (cfg.images_dir / name).unlink()
            except FileNotFoundError:
                pass

    @app.delete("/api/photos/{photo_id}", status_code=204)
    def delete_photo(photo_id: int):
        p = get_photo(photo_id)
        _delete_files(p)
        db.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
        touch(p["survey_id"])
        return Response(status_code=204)

    @app.get("/api/photos/{photo_id}/image")
    def photo_image(photo_id: int):
        p = get_photo(photo_id)
        return FileResponse(
            cfg.images_dir / p["display_file"],
            media_type="image/jpeg",
            headers={"Cache-Control": "private, max-age=31536000, immutable"},
        )

    @app.get("/api/photos/{photo_id}/thumb")
    def photo_thumb(photo_id: int):
        p = get_photo(photo_id)
        thumb = cfg.images_dir / f"{Path(p['display_file']).stem}_thumb.jpg"
        if not thumb.exists():
            img = Image.open(cfg.images_dir / p["display_file"])
            img.thumbnail((480, 480), Image.LANCZOS)
            img.save(thumb, "JPEG", quality=80)
        return FileResponse(
            thumb, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"}
        )

    @app.get("/api/photos/{photo_id}/original")
    def photo_original(photo_id: int):
        p = get_photo(photo_id)
        return FileResponse(cfg.images_dir / p["original_file"], filename=p["original_name"] or None)

    @app.get("/api/photos/{photo_id}/annotated.jpg")
    def photo_annotated(photo_id: int, max_side: int | None = None):
        photo = photo_out(photo_id)
        p = get_photo(photo_id)
        img = report.annotate(cfg.images_dir / p["display_file"], photo, max_side=max_side)
        return Response(report.to_jpeg_bytes(img), media_type="image/jpeg")

    # ---------- marcações (correção manual) ----------
    @app.post("/api/photos/{photo_id}/marks", status_code=201)
    def add_mark(photo_id: int, body: MarkIn):
        p = get_photo(photo_id)
        db.execute(
            "INSERT INTO marks(photo_id, x, y, source, created_at) VALUES (?,?,?,'manual',?)",
            (photo_id, body.x, body.y, now()),
        )
        touch(p["survey_id"])
        return photo_out(photo_id)

    def _mark(mark_id: int) -> dict[str, Any]:
        m = db.one("SELECT * FROM marks WHERE id = ?", (mark_id,))
        if not m:
            raise HTTPException(404, "Marcação não encontrada")
        return m

    @app.delete("/api/marks/{mark_id}")
    def delete_mark(mark_id: int):
        m = _mark(mark_id)
        if m["source"] == "auto":
            # Mantida como "removida" para estatísticas de falsos positivos.
            db.execute("UPDATE marks SET removed = 1 WHERE id = ?", (mark_id,))
        else:
            db.execute("DELETE FROM marks WHERE id = ?", (mark_id,))
        return photo_out(m["photo_id"])

    @app.post("/api/marks/{mark_id}/restore")
    def restore_mark(mark_id: int):
        m = _mark(mark_id)
        db.execute("UPDATE marks SET removed = 0 WHERE id = ?", (mark_id,))
        return photo_out(m["photo_id"])

    # ---------- relatórios ----------
    def _full(survey_id: int) -> dict[str, Any]:
        get_survey(survey_id)
        data = consolidate(db, survey_id)
        data["photos"] = [photo_out(p["id"]) for p in data["photos"]]
        return data

    def _slug(name: str) -> str:
        ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        slug = "".join(ch if ch.isalnum() else "-" for ch in ascii_name.lower()).strip("-")
        return slug[:50] or "contagem"

    @app.get("/api/surveys/{survey_id}/report.json")
    def report_json(survey_id: int):
        return _full(survey_id)

    @app.get("/api/surveys/{survey_id}/report.csv")
    def report_csv(survey_id: int):
        data = _full(survey_id)
        body = "﻿" + report.csv_report(data)  # BOM para Excel
        name = _slug(data["survey"]["name"])
        return Response(
            body,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
        )

    @app.get("/api/surveys/{survey_id}/report.html", response_class=HTMLResponse)
    def report_html(survey_id: int, download: bool = False):
        data = _full(survey_id)
        images = {}
        for p in data["photos"]:
            if p["status"] != "done":
                continue
            raw = get_photo(p["id"])
            img = report.annotate(cfg.images_dir / raw["display_file"], p, max_side=2000)
            images[p["id"]] = report.to_jpeg_bytes(img, quality=85)
        html_doc = report.html_report(data, images)
        headers = {}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{_slug(data["survey"]["name"])}.html"'
        return HTMLResponse(html_doc, headers=headers)

    # ---------- frontend estático (PWA) ----------
    static_dir = cfg.static_dir
    if static_dir.exists() and (static_dir / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str, request: Request):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Not Found"}, status_code=404)
            candidate = (static_dir / path).resolve()
            if path and candidate.is_file() and static_dir.resolve() in candidate.parents:
                headers = {}
                if candidate.name in ("sw.js", "index.html", "manifest.webmanifest"):
                    headers["Cache-Control"] = "no-cache"
                return FileResponse(candidate, headers=headers)
            return FileResponse(static_dir / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
