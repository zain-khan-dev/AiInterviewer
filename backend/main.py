from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from db import init_db
from routers.health import router as health_router
from routers.gladia import router as gladia_router
from routers.problems import router as problems_router
from routers.scorecard import router as scorecard_router
from routers.session import router as session_router
from routers.ws import router as ws_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    yield


app = FastAPI(title="AI Interviewer Backend", version="1.0.0", lifespan=lifespan)

cors_origins_env = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
allowed_origins = [origin.strip() for origin in cors_origins_env.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(gladia_router)
app.include_router(problems_router)
app.include_router(session_router)
app.include_router(scorecard_router)
app.include_router(ws_router)
