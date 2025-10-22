"""
Main entry point for the unified Smriti FastAPI application.

Exports the FastAPI app directly for ASGI servers (Uvicorn workers).
No WSGI adapter needed since we use Gunicorn with UvicornWorker.
"""
from app.main import app

if __name__ == "__main__":
    import uvicorn
    # When running directly, use Uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5000)