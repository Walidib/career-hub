"""Gunicorn settings for the production image.

Gunicorn is the production web server: it starts several worker processes,
each running the Flask app, and hands each request to a free one. It reads
this file with `gunicorn -c python:career_hub.gunicorn_conf`: every
module-level name below is a gunicorn setting.

Hosting platforms tell the app which port to listen on with PORT, and often
suggest a worker count with WEB_CONCURRENCY, so both come from the environment.
"""

import os

# 0.0.0.0 listens on every network interface, so the host can reach the container.
bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"

# Separate processes, each handling one request at a time. Two suit a small
# server; raise WEB_CONCURRENCY on a bigger one.
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))

# Load the app once, before starting the workers: a configuration or content
# error stops gunicorn straight away, and workers share memory for the code.
preload_app = True

# Restart a worker if a request takes longer than this many seconds.
timeout = 30
# On shutdown, give requests in progress this long to finish.
graceful_timeout = 30
# Keep an idle connection from the host's proxy open this many seconds.
keepalive = 5

# Replace each worker after about 1000 requests, so slow memory growth can't
# build up. The jitter spreads the restarts so workers don't all restart at once.
max_requests = 1000
max_requests_jitter = 100

# "-" means standard output and standard error, where hosts collect logs.
accesslog = "-"
errorlog = "-"

# One line per request, without the visitor's IP address, so the host's logs
# keep no IP addresses (the booking page's privacy notice promises IPs are
# kept no longer than a day, in the rate limiter only). The placeholders:
# %(t)s time, %(r)s request line, %(s)s status, %(b)s response size,
# %(M)s duration in milliseconds.
access_log_format = '%(t)s "%(r)s" %(s)s %(b)s %(M)sms'

# Gunicorn 25.1+ opens a control socket in the home folder by default, for
# managing it at runtime with `gunicornc`. The container's user has no home
# folder, and nothing here uses gunicornc, so it's turned off. (Without this,
# every start logs "Control server error: Permission denied".)
control_socket_disable = True
