from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import web


def test_console_pages_are_served_and_unknown_paths_are_not(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<title>Dellivery Rescue</title>")
    app = FastAPI()
    web.serve(app, tmp_path)
    client = TestClient(app)
    for path in ("/desk", "/desk/results", "/desk/cases/abc", "/c/token"):
        response = client.get(path)
        assert response.status_code == 200 and response.headers["referrer-policy"] == "no-referrer"
    assert client.get("/", follow_redirects=False).headers["location"] == "/desk"
    assert client.get("/api/nothing").status_code == 404 and client.get("/assets/../index.py").status_code == 404
