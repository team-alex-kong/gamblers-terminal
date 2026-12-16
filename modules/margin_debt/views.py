"""FastAPI router for the Margin Debt module: dashboard + JSON API."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from core.module import make_templates

from . import cache

SLUG = "margin-debt"

router = APIRouter()
templates = make_templates(__file__)


@router.get("/", include_in_schema=False)
def dashboard(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "dashboard.html", {"api_base": f"/{SLUG}/api", **cache.get()})


@router.get("/api/data", response_model=None)
def api_data() -> dict[str, object]:
    return cache.get()


@router.post("/api/refresh", response_model=None)
def api_refresh() -> dict[str, object]:
    try:
        return cache.refresh()
    except cache.Busy:
        raise HTTPException(status_code=409, detail="refresh already in progress") from None
