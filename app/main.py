"""Aplicación web del Colectivo Ajkem Na'oj."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

CARPETA_PLANTILLAS = Path(__file__).resolve().parent / "templates"

app = FastAPI(title="Sistema del Colectivo Ajkem Na'oj")
plantillas = Jinja2Templates(directory=CARPETA_PLANTILLAS)


@app.get("/", response_class=HTMLResponse)
def inicio(request: Request):
    """Página de inicio (provisional hasta tener el login en S1-04)."""
    return plantillas.TemplateResponse(request, "inicio.html")
