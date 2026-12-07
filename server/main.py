"""Maths DEM-correction server.   uv run uvicorn main:app --app-dir server --port 8000"""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import routes
import tle_routes
from paths import ROOT

try:                                            # .env holds the optional keys (LLM providers, Cloudinary); the server runs without them
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", encoding="utf-8-sig")
except Exception:
    pass

import ask_routes
import datasets_routes
import dem_routes
import eda_routes
import ops_routes
import region_routes
import sdg_routes
import sdg_forecast_routes
import sdg_terrain_routes

app = FastAPI(title="Maths DEM correction", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("GHATS_CORS", "http://localhost:5173,http://127.0.0.1:5173").split(","), allow_methods=["*"], allow_headers=["*"])
app.include_router(routes.router)
app.include_router(tle_routes.router)
app.include_router(eda_routes.router)
app.include_router(datasets_routes.router)
app.include_router(dem_routes.router)
app.include_router(ask_routes.router)
app.include_router(region_routes.router)
app.include_router(sdg_routes.router)
app.include_router(sdg_forecast_routes.router)
app.include_router(sdg_terrain_routes.router)
app.include_router(ops_routes.router)
app.add_middleware(ops_routes.RequestStats)


@app.get("/")
def root():
    return {"service": "Maths DEM correction", "docs": "/docs", "health": "/api/health"}
