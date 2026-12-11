#!/bin/sh
set -eu
# Render's public listener is Nginx on port 10000. The WSGI app is private.
PORT=8000 python /app/app.py &
exec nginx -g 'daemon off;'
