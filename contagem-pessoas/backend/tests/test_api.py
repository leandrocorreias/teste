import time

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

from .conftest import jpeg_bytes


def new_survey(client, sectors=("A", "B")):
    r = client.post("/api/surveys", json={"name": "Praça Norte", "location": "Shopping X", "sectors": list(sectors)})
    assert r.status_code == 201
    return r.json()


def upload(client, sid, sector_id=None, **kw):
    data = {"sector_id": str(sector_id)} if sector_id else {}
    r = client.post(f"/api/surveys/{sid}/photos", files={"file": ("f.jpg", jpeg_bytes(**kw), "image/jpeg")}, data=data)
    assert r.status_code == 201, r.text
    return r.json()


def detect(client, pid, **body):
    r = client.post(f"/api/photos/{pid}/detect", json=body or {"model": "person", "preset": "max"})
    assert r.status_code == 200, r.text
    # Em segundo plano: consulta até terminar
    for _ in range(200):
        p = client.get(f"/api/photos/{pid}").json()
        if p["status"] != "processing":
            return p
        time.sleep(0.05)
    raise AssertionError("detecção não terminou")


def test_upload_keeps_original_resolution_and_orientation(client):
    s = new_survey(client)
    sid = s["survey"]["id"]
    p = upload(client, sid, size=(4032, 3024))
    assert (p["width"], p["height"]) == (4032, 3024)
    # EXIF orientation 6 (90° horário) deve ser aplicada
    p2 = upload(client, sid, size=(4032, 3024), exif_orientation=6)
    assert (p2["width"], p2["height"]) == (3024, 4032)
    orig = client.get(f"/api/photos/{p['id']}/original")
    assert orig.status_code == 200 and len(orig.content) > 0


def test_detect_and_numbered_marks(client):
    s = new_survey(client)
    sid, sec = s["survey"]["id"], s["sectors"][0]["id"]
    p = upload(client, sid, sec)
    p = detect(client, p["id"])
    assert p["status"] == "done"
    assert p["count"] == 3
    numbers = sorted(m["number"] for m in p["marks"])
    assert numbers == [1, 2, 3]
    assert p["detection_meta"]["params"]["slice_size"] == 512


def test_manual_correction(client):
    s = new_survey(client)
    sid, sec = s["survey"]["id"], s["sectors"][0]["id"]
    p = detect(client, upload(client, sid, sec)["id"])
    auto_id = p["marks"][0]["id"]
    p = client.delete(f"/api/marks/{auto_id}").json()
    assert p["count"] == 2 and p["removed_auto"] == 1
    p = client.post(f"/api/photos/{p['id']}/marks", json={"x": 0.5, "y": 0.5}).json()
    assert p["count"] == 3 and p["manual_added"] == 1
    manual = next(m for m in p["marks"] if m["source"] == "manual")
    p = client.delete(f"/api/marks/{manual['id']}").json()
    assert p["count"] == 2 and all(m["source"] == "auto" for m in p["marks"])
    p = client.post(f"/api/marks/{auto_id}/restore").json()
    assert p["count"] == 3
    # Re-detecção preserva marcações manuais
    client.post(f"/api/photos/{p['id']}/marks", json={"x": 0.6, "y": 0.6})
    p = detect(client, p["id"])
    assert p["count"] == 4


def test_roi_limits_count(client):
    s = new_survey(client)
    sid, sec = s["survey"]["id"], s["sectors"][0]["id"]
    p = detect(client, upload(client, sid, sec)["id"])
    # Metade esquerda: caixas em x~0.2 (duas) dentro, x~0.8 fora
    roi = [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]
    p = client.patch(f"/api/photos/{p['id']}", json={"roi": roi}).json()
    assert p["count"] == 2 and p["outside_roi"] == 1
    assert sorted(m["number"] for m in p["marks"] if m["number"]) == [1, 2]
    p = client.patch(f"/api/photos/{p['id']}", json={"clear_roi": True}).json()
    assert p["count"] == 3


def test_overlapping_photos_in_same_sector_are_not_summed(client):
    s = new_survey(client, sectors=("A", "B"))
    sid = s["survey"]["id"]
    a, b = s["sectors"][0]["id"], s["sectors"][1]["id"]
    p1 = detect(client, upload(client, sid, a)["id"])
    c = client.get(f"/api/surveys/{sid}").json()
    assert c["sectors"][0]["count"] == 3 and c["total"] == 3 and not c["complete"]
    # Segunda foto no MESMO setor: não soma automaticamente.
    p2 = detect(client, upload(client, sid, a)["id"])
    c = client.get(f"/api/surveys/{sid}").json()
    assert c["sectors"][0]["status"] == "needs_choice"
    assert c["sectors"][0]["count"] is None and c["total"] == 0
    assert any("não são somadas" in w for w in c["warnings"])
    # Escolhe a foto de referência
    client.patch(f"/api/photos/{p2['id']}", json={"counted": True})
    c = client.get(f"/api/surveys/{sid}").json()
    assert c["sectors"][0]["reference_photo_id"] == p2["id"] and c["total"] == 3
    # Só uma referência por setor
    client.patch(f"/api/photos/{p1['id']}", json={"counted": True})
    c = client.get(f"/api/surveys/{sid}").json()
    flags = {p["id"]: p["counted"] for p in c["photos"]}
    assert flags == {p1["id"]: True, p2["id"]: False}
    # Setor B (não sobreposto) soma
    detect(client, upload(client, sid, b)["id"])
    c = client.get(f"/api/surveys/{sid}").json()
    assert c["total"] == 6 and c["complete"]


def test_unassigned_photo_not_counted(client):
    s = new_survey(client, sectors=("A",))
    sid = s["survey"]["id"]
    detect(client, upload(client, sid)["id"])
    c = client.get(f"/api/surveys/{sid}").json()
    assert c["total"] == 0
    assert any("sem setor" in w for w in c["warnings"])


def test_accuracy_with_manual_reference(client):
    s = new_survey(client, sectors=("A",))
    sid, sec = s["survey"]["id"], s["sectors"][0]["id"]
    p = detect(client, upload(client, sid, sec)["id"])
    client.delete(f"/api/marks/{p['marks'][0]['id']}")  # 1 falso positivo
    client.post(f"/api/photos/{p['id']}/marks", json={"x": 0.5, "y": 0.5})
    client.post(f"/api/photos/{p['id']}/marks", json={"x": 0.6, "y": 0.5})  # 2 falsos negativos
    client.patch(f"/api/photos/{p['id']}", json={"reference_count": 4})
    acc = client.get(f"/api/surveys/{sid}").json()["accuracy"]
    assert acc["auto_vs_reference"]["mae"] == 1  # auto 3 vs 4
    assert acc["final_vs_reference"]["mae"] == 0  # final 4 vs 4
    assert abs(acc["corrections"]["precision"] - 2 / 3) < 1e-9
    assert abs(acc["corrections"]["recall"] - 2 / 4) < 1e-9


def test_reports(client):
    s = new_survey(client, sectors=("A",))
    sid, sec = s["survey"]["id"], s["sectors"][0]["id"]
    detect(client, upload(client, sid, sec)["id"])
    csv = client.get(f"/api/surveys/{sid}/report.csv")
    assert csv.status_code == 200 and "Total consolidado;3" in csv.text
    html = client.get(f"/api/surveys/{sid}/report.html")
    assert html.status_code == 200 and "3 pessoas" in html.text and "data:image/jpeg;base64" in html.text
    js = client.get(f"/api/surveys/{sid}/report.json").json()
    assert js["total"] == 3 and len(js["photos"][0]["marks"]) == 3
    ann = client.get(f"/api/photos/{js['photos'][0]['id']}/annotated.jpg")
    assert ann.headers["content-type"] == "image/jpeg"


def test_history_and_delete(client):
    s1 = new_survey(client)
    new_survey(client)
    assert len(client.get("/api/surveys").json()) == 2
    assert client.delete(f"/api/surveys/{s1['survey']['id']}").status_code == 204
    assert len(client.get("/api/surveys").json()) == 1


def test_invalid_upload(client):
    sid = new_survey(client)["survey"]["id"]
    r = client.post(f"/api/surveys/{sid}/photos", files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 400


def test_head_model_missing_returns_503_not_fake(cfg):
    """Sem pesos do modelo de cabeças, a API deve falhar explicitamente (nunca simular)."""
    client = TestClient(create_app(cfg))  # detector real
    sid = client.post("/api/surveys", json={"name": "x"}).json()["survey"]["id"]
    pid = client.post(f"/api/surveys/{sid}/photos", files={"file": ("f.jpg", jpeg_bytes(), "image/jpeg")}).json()["id"]
    r = client.post(f"/api/photos/{pid}/detect", json={"model": "head"})
    assert r.status_code == 503
    r = client.post(f"/api/photos/{pid}/detect?wait=true", json={"model": "head"})
    assert r.status_code == 503
    p = client.get(f"/api/photos/{pid}").json()
    assert p["status"] == "error" and p["marks"] == []
    models = {m["id"]: m for m in client.get("/api/models").json()}
    assert models["head"]["available"] is False


def test_detect_wait_mode(client):
    s = new_survey(client, sectors=("A",))
    sid, sec = s["survey"]["id"], s["sectors"][0]["id"]
    pid = upload(client, sid, sec)["id"]
    r = client.post(f"/api/photos/{pid}/detect?wait=true", json={})
    assert r.status_code == 200 and r.json()["status"] == "done" and r.json()["count"] == 3


def test_access_code(cfg, stub):
    cfg.access_code = "segredo123"
    c = TestClient(create_app(cfg, detect_fn=stub))
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/auth").json() == {"required": True, "ok": False}
    assert c.get("/api/surveys").status_code == 401
    assert c.post("/api/login", json={"code": "errado"}).status_code == 401
    assert c.post("/api/login", json={"code": "segredo123"}).status_code == 200
    assert c.get("/api/auth").json()["ok"] is True
    assert c.get("/api/surveys").status_code == 200
