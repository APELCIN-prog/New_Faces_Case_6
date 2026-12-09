"""Точка входа демо-API: uvicorn app.main:app --reload"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api import routes_calc, routes_pdf, routes_policy
from app.config import settings
from app.security import policy_limiter

app = FastAPI(
    title=settings.app_name,
    version="0.1.0-demo",
    description="Case 6 «Страховой разбор»: полис PDF → условия → человеческий язык → симуляция «что если» + аудит «дыр».",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.state.limiter = policy_limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.include_router(routes_policy.router)
app.include_router(routes_calc.router)
app.include_router(routes_pdf.router)


@app.get("/api/v1/health")
async def health():
    return {
        "status": "ok",
        "extraction_mode": "llm" if settings.gigachat_api_key else "rules",
    }


# Демо-фронт (frontend/index.html) раздаём с того же сервера.
_static = Path(__file__).resolve().parents[2] / "frontend"
if _static.exists():
    app.mount("/", StaticFiles(directory=str(_static), html=True), name="frontend")
