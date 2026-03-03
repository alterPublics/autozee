from contextlib import asynccontextmanager

from fastapi import FastAPI

from autozee.api.scrape import router as scrape_router
from autozee.database import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Autozee", version="0.1.0", lifespan=lifespan)

app.include_router(scrape_router)


@app.get("/health")
async def health():
    return {"status": "ok"}
