from celery import Celery
from backend.config import CELERY_BROKER_URL

# Initialize Celery using Redis as the broker
celery_app = Celery(
    "vibe_tasks",
    broker=CELERY_BROKER_URL,
    backend=CELERY_BROKER_URL
)

celery_app.conf.update(
    task_serializer='json',
    result_serializer='json',
    accept_content=['json'],
    timezone='UTC',
    enable_utc=True,
)

@celery_app.task(name="ping")
def ping_task():
    """Dummy task to verify worker connectivity."""
    return "pong"
