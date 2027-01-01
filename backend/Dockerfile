# syntax=docker/dockerfile:1.7
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production

WORKDIR /app

RUN addgroup --system app && adduser --system --ingroup app app

COPY backend/requirements /app/requirements
RUN python -m pip install --no-cache-dir -r /app/requirements/production.txt

COPY --chown=app:app backend /app

# The WORKDIR itself is root-owned, so create the collectstatic target with the
# runtime user's ownership before dropping privileges.
RUN mkdir -p /app/staticfiles && chown app:app /app/staticfiles

USER app

# Collect admin/API static assets at build time. No real secret or database is
# used here; runtime secrets are injected by the deployment environment.
RUN DJANGO_SETTINGS_MODULE=config.settings.development \
    DJANGO_SECRET_KEY=build-time-only-collectstatic-key \
    python manage.py collectstatic --noinput

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live/', timeout=3)"

CMD ["gunicorn", "config.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "3", \
     "--timeout", "60", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
