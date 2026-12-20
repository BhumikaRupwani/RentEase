"""Serve the API and production React build from one origin."""
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from backend.main import app

dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="web")
