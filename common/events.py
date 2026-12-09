"""
Pub/Sub simulado.

``publish()`` escribe el evento en el log ``events``. Pendiente: guardarlo también en una
colección ``OutboxEvent`` consultable desde el admin de Django y, más adelante, publicarlo en
Pub/Sub con el patrón outbox.
"""

import json
import logging
import uuid

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger("events")


def publish(event_type, data):
    event = {
        "id": f"ev_{uuid.uuid4().hex[:12]}",
        "type": event_type,
        "source": settings.SERVICE_NAME,
        "occurredAt": timezone.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data": data,
    }
    logger.info("publish %s", json.dumps(event, ensure_ascii=False))
    return event
