"""Serve the API and production React build from one origin."""
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from backend.main import app


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self)")
    # Prevent shared caches from storing private authenticated API responses.
    # Apply to all API requests, including authentication errors.
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    # Revalidate the app shell on navigation so releases do not leave visitors
    # pointing to an obsolete hashed bundle. Keep private API responses no-store.
    if request.method in ("GET", "HEAD") and request.url.path in ("/", "/index.html"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    # This policy applies to the built application, not the separately served
    # Swagger/ReDoc documentation which loads its own scripts from a CDN.
    if response.headers.get("Content-Type", "").startswith("text/html") and request.url.path not in ("/docs", "/docs/oauth2-redirect", "/redoc"):
        response.headers.setdefault("Content-Security-Policy",
            "default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: blob: https://*.tile.openstreetmap.org; "
            "connect-src 'self' ws: wss:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
    return response


dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="web")
