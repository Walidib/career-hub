#!/bin/sh
# Starts the web app on hosts without a separate migration step (Render's
# free plan): apply the database migrations, then start gunicorn.
#
# It lives in the image as /usr/local/bin/start-web, so the host only has to
# run the single word `start-web`, with no quotes for it to misread.

# -e: stop at the first command that fails, so gunicorn never starts on a
# database whose migrations didn't apply.
set -e

flask db upgrade

# exec replaces this shell with gunicorn, so the host's stop signal reaches
# gunicorn directly and it can finish requests in progress.
exec gunicorn -c python:career_hub.gunicorn_conf "career_hub:create_app()"
