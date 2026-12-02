from fastapi import APIRouter

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def health():
    return {
        "status": "ok",
    }


@router.get("/ready")
def readiness():
    from fastapi.responses import JSONResponse
    from app.db.database import get_connection
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1").fetchone()
        return {"status":"ready"}
    except Exception:
        return JSONResponse(status_code=503,content={"status":"unavailable"})
