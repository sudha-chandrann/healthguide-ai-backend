from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from documents.ingestion.resources import get_collection
from documents.models import Document


class Command(BaseCommand):
    help = "Queue a completed or failed document for processing again."

    def add_arguments(self, parser):
        parser.add_argument("document_id")

    def handle(self, *args, **options):
        with transaction.atomic():
            documents = Document.objects.select_for_update()
            document = documents.filter(pk=options["document_id"]).first()
            if document is None:
                raise CommandError("Document not found.")
            if document.status not in ("completed", "failed"):
                raise CommandError("The document is already queued or processing.")
            if document.status == "completed" and not document.active_ingestion_id:
                self.label_old_chunks(document)
            document.status = Document.Status.PENDING
            document.save(update_fields=["status", "active_ingestion_id"])
        self.stdout.write("Queued. The ingestion worker will process it.")

    def label_old_chunks(self, document):
        """Give chunks made before versioning a version, so they stay searchable."""
        collection = get_collection()
        found = collection.get(where={"document_id": str(document.id)})
        for start in range(0, len(found["ids"]), 100):
            collection.update(
                ids=found["ids"][start : start + 100],
                metadatas=[
                    {**m, "ingestion_id": "legacy"}
                    for m in found["metadatas"][start : start + 100] # type: ignore
                ],
            )
        document.active_ingestion_id = "legacy"