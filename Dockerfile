FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_PORT=8000

RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY app.py /app/app.py
COPY public/ /srv/site/public/
# Keep the challenge's intentionally exposed Git metadata in a normal
# tracked build-context directory; restore it to the web root inside image.
COPY git-history/ /srv/site/.git/
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY start.sh /start.sh
RUN chmod +x /start.sh && nginx -t

EXPOSE 10000
CMD ["/start.sh"]
