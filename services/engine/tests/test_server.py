from fastapi.testclient import TestClient

from chillerdesign.server import app

c = TestClient(app)


def test_roundtrip():
    st = c.post("/api/projects", json={"sample": "office"}).json()
    sid = st["session"]
    r = c.post(f"/api/projects/{sid}/patch", json={"patches": [{"path": "plant.n_duty", "value": 2}]}).json()
    assert r["results"]["data"]["chillers"]["n_duty"] == 2
    assert c.get(f"/api/projects/{sid}/options").status_code == 200
    x = c.get(f"/api/projects/{sid}/boq.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
