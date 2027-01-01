from celery import Celery

# Do not set a default DJANGO_SETTINGS_MODULE here. This module is imported by
# config/__init__.py, which in turn is imported before config.wsgi/asgi runs;
# a development default here would silently override their production default.
# The settings module must be supplied by manage.py, the container environment,
# or the Celery command line.
app = Celery("chapino")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
