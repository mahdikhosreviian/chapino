import pytest

from apps.common.tasks import ping
from config.celery import app as celery_app


def test_celery_app_name_and_eager_mode(settings):
    assert celery_app.main == "chapino"
    assert settings.CELERY_TASK_ALWAYS_EAGER is True


def test_ping_task_runs_eagerly():
    result = ping.delay()
    assert result.get(timeout=5) == "pong"
