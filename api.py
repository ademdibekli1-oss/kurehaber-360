import os
from typing import Optional
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
import db

app = FastAPI(title="KüreHaber 360° API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    db.init_db()


@app.get("/")
def serve_web():
    for candidate in ("index.html", os.path.join("web", "index.html")):
        if os.path.exists(candidate):
            return FileResponse(candidate)
    return JSONResponse({"status": "KüreHaber 360° API aktif", "endpoints": ["/api/news", "/api/health"]})


@app.get("/api/news")
def get_news(region: Optional[str] = None, limit: int = 50):
    with db.get_conn() as conn:
        if region and region != "all":
            rows = conn.execute(
                "SELECT * FROM articles WHERE region = ? ORDER BY importance_score DESC, created_at DESC LIMIT ?",
                (region, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM articles ORDER BY importance_score DESC, created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/health")
def get_health():
    with db.get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        posted = conn.execute("SELECT COUNT(*) FROM articles WHERE posted_to_x = 1").fetchone()[0]
        regions = conn.execute(
            "SELECT region, COUNT(*) as cnt FROM articles GROUP BY region"
        ).fetchall()
    return {
        "status": "ok",
        "total_articles": total,
        "posted_to_x": posted,
        "by_region": {r["region"]: r["cnt"] for r in regions},
    }


@app.post("/api/command")
async def remote_command(payload: dict):
    cmd = str(payload.get("command", "")).strip().lower()
    if cmd.startswith("/tara"):
        return {"ok": True, "message": "7/24 Bot: Manuel tarama tetiklendi."}
    if cmd.startswith("/ozet"):
        return {"ok": True, "message": "7/24 Bot: Günün özeti hazırlanıyor."}
    if cmd.startswith("/paylas"):
        return {"ok": True, "message": f"7/24 Bot: Yayın komutu alındı ({cmd})."}
    return {"ok": True, "message": f"Komut işlendi: {cmd}"}
