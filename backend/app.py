"""入口 shim。生产请用 `uvicorn app.main:app` 启动。
保留是为了 `python backend/app.py` 的本地启动还能用。"""
from app.main import app  # noqa: F401

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
