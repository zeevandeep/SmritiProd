"""
Gunicorn configuration optimized for audio transcription processing.
"""

# Server socket
bind = "0.0.0.0:5000"

# Worker processes
workers = 3  # Multiple workers to prevent deadlock with background threads
worker_class = "sync"

# Timeout settings for batch processing and audio transcription
timeout = 720  # 12 minutes for batch processing and audio transcription
keepalive = 60
graceful_timeout = 60

# Memory and restart settings
max_requests = 500  # Restart worker after 500 requests to prevent memory leaks
max_requests_jitter = 50
worker_tmp_dir = "/dev/shm"  # Use shared memory for better performance

# Logging
accesslog = "-"
errorlog = "-"
loglevel = "info"

# Performance
preload_app = True
worker_connections = 1000

# Development settings
reload = True
reuse_port = True