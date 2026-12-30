import uuid

from django.db import models


class Document(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSING = "processing"
        COMPLETED = "completed"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    title = models.CharField(max_length=255, blank=True)
    file_path = models.CharField(max_length=500, blank=True)
    file_hash = models.CharField(
        max_length=64, unique=True, null=True, blank=True, editable=False
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    error_message = models.TextField(blank=True)
    active_ingestion_id = models.CharField(max_length=32, blank=True, editable=False)
    class Meta:
        ordering = ["-uploaded_at", "id"]

    def __str__(self):
        return self.name

    def to_dict(self):
        return {
            "id": str(self.id),
            "name": self.name,
            "title": self.title,
            "uploaded_at": self.uploaded_at.isoformat(),
            "status": self.status,
            "error_message": self.error_message,
        }