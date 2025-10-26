#!/bin/bash
# Start server with async-capable workers for streaming support
gunicorn --bind 0.0.0.0:5000 --reuse-port --reload --worker-class uvicorn.workers.UvicornWorker main:app
