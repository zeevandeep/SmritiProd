"""
Main entry point for the unified Smriti FastAPI application.
"""
from asgi_adapter import WsgiAdapter
from app.main import app as fastapi_app

# Create WSGI adapter for gunicorn compatibility
# Gunicorn uses WSGI worker, FastAPI is ASGI, so we need an adapter
app = WsgiAdapter(fastapi_app)

if __name__ == "__main__":
    import uvicorn
    # When running directly, use the FastAPI app without adapter
    uvicorn.run(fastapi_app, host="0.0.0.0", port=5000)