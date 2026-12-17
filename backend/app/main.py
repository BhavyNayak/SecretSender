"""SecretSender — personal Email <-> Telegram relay. FastAPI entrypoint."""
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, conversations, email, health, telegram
from app.core.config import get_settings

settings = get_settings()
logging.basicConfig(level=settings.log_level.upper())

app = FastAPI(
    title="SecretSender",
    description="Personal Email <-> Telegram relay for your own accounts.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_V1 = "/api/v1"
app.include_router(health.router, prefix=API_V1)
app.include_router(auth.router, prefix=API_V1)
app.include_router(telegram.router, prefix=API_V1)
app.include_router(email.router, prefix=API_V1)
app.include_router(conversations.router, prefix=API_V1)


@app.get("/")
async def root() -> dict:
    return {"service": "SecretSender", "version": app.version, "docs": "/docs"}
