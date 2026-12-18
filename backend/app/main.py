import asyncio, logging
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from sqlalchemy import text
from .db import get_db
from fastapi.middleware.cors import CORSMiddleware
from .auth import router, seed_owner
from .sharing import router as sharing_router
from .config import settings
from .notifications import mailer, router as notification_router
from .brokers import router as broker_router
from .analytics import router as analytics_router
from .ai import router as ai_router
from .automation import router as auto_router, runner
from .paper import matcher, router as paper_router
from .market import router as market_router
from .broker_hub import router as hub_router

@asynccontextmanager
async def lifespan(_):
    if not (settings.resend_api_key or settings.smtp_host):
        logging.warning("No RESEND_API_KEY or SMTP_HOST: emails (verification, password reset) are only written to ./outbox")
    try:
        seed_owner()
    except Exception:
        logging.exception("Could not prepare the owner account")
    tasks = [asyncio.create_task(matcher()), asyncio.create_task(runner()), asyncio.create_task(mailer())]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="TradePilot AI", version="0.4.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])
app.include_router(router)
app.include_router(sharing_router)
app.include_router(notification_router)
app.include_router(market_router)
app.include_router(paper_router)
app.include_router(ai_router)
app.include_router(auto_router)
app.include_router(broker_router)
app.include_router(analytics_router)
app.include_router(hub_router)


@app.get("/health")
def health(db=Depends(get_db)):
    db.execute(text("SELECT 1"))  # fails if the database is unreachable
    return {"status": "ok"}
