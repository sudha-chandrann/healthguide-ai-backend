import hashlib
import logging
import uuid
from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import DatabaseError, IntegrityError, transaction
from pypdf import PdfReader

from .models import Document

logger = logging.getLogger(__name__)


class InvalidPDF(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class DuplicateDocument(Exception):
    def __init__(self, document):
        super().__init__("This file has already been uploaded.")
        self.document = document


def read_valid_pdf(upload):
    if not upload.name.lower().endswith(".pdf"):
        raise InvalidPDF("Only .pdf files are accepted.", 415)
    if upload.size == 0:
        raise InvalidPDF("The file is empty.")
    if upload.size > settings.MAX_UPLOAD_SIZE:
        raise InvalidPDF("The file is too large.", 413)

    content = upload.read()
    if not content.startswith(b"%PDF-"):
        raise InvalidPDF("The file is not a PDF.", 415)

    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted:
            raise InvalidPDF("Password-protected PDFs are not supported.")
        if len(reader.pages) == 0:
            raise InvalidPDF("The PDF has no readable pages.")
        for page in reader.pages:
            page.extract_text()
    except InvalidPDF:
        raise
    except Exception as exc:
        logger.warning("Rejected unreadable PDF: %s", exc)
        raise InvalidPDF("The PDF is corrupted or unreadable.") from exc
    return content


def save_document(name, title, content):
    file_hash = hashlib.sha256(content).hexdigest()
    existing = Document.objects.filter(file_hash=file_hash).first()
    if existing:
        raise DuplicateDocument(existing)

    document_id = uuid.uuid4()
    path = default_storage.save(f"documents/{document_id}.pdf", ContentFile(content))
    try:
        with transaction.atomic():
            return Document.objects.create(
                id=document_id,
                name=name[:255],
                title=title,
                file_path=path,
                file_hash=file_hash,
            )
    except IntegrityError:
        default_storage.delete(path)
        existing = Document.objects.filter(file_hash=file_hash).first()
        if existing:
            raise DuplicateDocument(existing)
        raise
    except DatabaseError:
        default_storage.delete(path)
        raise