import logging
import time

from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections

from documents.ingestion.graph import ingestion_graph
from documents.models import Document

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Process pending documents."

    def handle(self, *args, **options):
        Status = Document.Status
        Document.objects.filter(status=Status.PROCESSING).update(status=Status.PENDING)
        self.stdout.write("Worker started. Press Ctrl+C to stop.")
        while True:
            try:
                close_old_connections()
                pending = Document.objects.filter(status=Status.PENDING)
                document = pending.order_by("uploaded_at").first()
                if document is None:
                    time.sleep(3)
                    continue
                if pending.filter(pk=document.pk).update(status=Status.PROCESSING):
                    ingestion_graph.invoke({"document_id": str(document.pk)})
                    logger.info("Finished document %s", document.pk)
            except DatabaseError:
                logger.exception("Database error in worker")
                time.sleep(5)
            except KeyboardInterrupt:
                break