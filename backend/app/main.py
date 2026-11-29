"""FastAPI 应用入口"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request

from app.api.kline import router as kline_router
from app.api.strategy import router as strategy_router
from app.api.watchlist import router as watchlist_router
from app.core.config import settings
from app.core.auth import authorize_business
from app.api.auth import router as auth_router
from app.api.operation_reminders import router as operation_reminders_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动时挂载定时调度，退出时关闭。"""
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def prevent_api_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(auth_router)
app.include_router(watchlist_router, dependencies=[Depends(authorize_business)])
app.include_router(kline_router, dependencies=[Depends(authorize_business)])
app.include_router(strategy_router, dependencies=[Depends(authorize_business)])
app.include_router(operation_reminders_router, dependencies=[Depends(authorize_business)])


@app.get("/health")
@app.get("/api/health")
def health() -> dict[str, str]:
    """健康检查（/health 供直连探活；/api/health 供前端经 /api 代理调用）"""
    return {"status": "ok"}
