from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from milk_study.api import router, ROOT

app = FastAPI(title="MarginOS — Milk Purchase Forecasting", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"], allow_methods=["GET", "POST"], allow_headers=["*"])
app.include_router(router)

@app.get("/api/health")
def health():
    return {"status": "ready" if (ROOT / "milk_report.json").exists() else "preparing", "commodity": "Milk"}
