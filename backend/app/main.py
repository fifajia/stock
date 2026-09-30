"""FastAPI 应用入口"""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.collect import router as collect_router
from app.api.kline import router as kline_router
from app.api.strategy import router as strategy_router
from app.api.watchlist import router as watchlist_router
from app.core.config import settings
from app.tasks.scheduler import start_scheduler, stop_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动时挂载定时调度，退出时关闭。"""
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.include_router(collect_router)
app.include_router(watchlist_router)
app.include_router(kline_router)
app.include_router(strategy_router)


@app.get("/health")
@app.get("/api/health")
def health() -> dict[str, str]:
    """健康检查（/health 供直连探活；/api/health 供前端经 /api 代理调用）"""
    return {"status": "ok"}
