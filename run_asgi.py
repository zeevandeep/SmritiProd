"""
ASGI entry point for Uvicorn server (supports WebSockets)

Run this instead of Gunicorn to enable:
- WebSocket support for OpenAI Realtime API (~320ms latency)
- Single scheduler instance (fixes duplicate job execution)
- Consistent in-memory caching (fixes cache invalidation issues)

Usage:
    python run_asgi.py
"""
import uvicorn
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",  # Run FastAPI app directly (not WSGI adapter)
        host="0.0.0.0",
        port=5000,
        reload=True,
        log_level="info",
        timeout_keep_alive=60,
        # Match Gunicorn's 12-minute timeout for audio transcription/batch processing
        timeout_graceful_shutdown=60,
        ws_ping_interval=20,  # WebSocket ping interval (keeps connections alive)
        ws_ping_timeout=20     # WebSocket ping timeout
    )
