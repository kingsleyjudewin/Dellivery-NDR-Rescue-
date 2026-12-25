"""Serves the built console (web/dist). Absent in development until `npm run build` is run."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
# The chat link is in the address, so it must not be sent on to anyone or kept in a cache.
HEADERS = {"Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
           "Cache-Control": "no-store"}


def serve(app: FastAPI, dist: Path = DIST) -> None:
    if not (dist / "index.html").is_file():
        return
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    async def page():
        return FileResponse(dist / "index.html", headers=HEADERS)

    for path in ("/desk", "/desk/results", "/desk/cases/{case_id}", "/c/{token}"):
        app.add_api_route(path, page, methods=["GET"], include_in_schema=False)

    async def home():
        return RedirectResponse("/desk")

    app.add_api_route("/", home, methods=["GET"], include_in_schema=False)
