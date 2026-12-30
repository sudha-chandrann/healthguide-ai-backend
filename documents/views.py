import logging

from django.core.files.storage import default_storage
from django.db import DatabaseError, transaction
from django.db.models import Count
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_http_methods
from pydantic import ValidationError

from core.permissions import admin_error

from .ingestion.resources import get_collection
from .models import Document
from .schemas import DocumentListQuery, TitleUpdate

logger = logging.getLogger(__name__)


def error(message, status):
    return JsonResponse({"error": message}, status=status)


@require_GET
def document_list(request):
    try:
        query = DocumentListQuery(**request.GET.dict())
    except ValidationError:
        return error("Invalid page, page_size or status.", 400)

    try:
        documents = Document.objects.all()
        if query.status:
            documents = documents.filter(status=query.status)
        start = (query.page - 1) * query.page_size
        total = documents.count()
        results = [d.to_dict() for d in documents[start : start + query.page_size]]
    except DatabaseError:
        logger.exception("Could not list documents")
        return error("Database unavailable.", 503)

    return JsonResponse(
        {
            "count": total,
            "page": query.page,
            "page_size": query.page_size,
            "results": results,
        }
    )


@require_GET
def document_status(request, document_id):
    try:
        document = Document.objects.filter(pk=document_id).first()
    except DatabaseError:
        logger.exception("Could not read status of %s", document_id)
        return error("Database unavailable.", 503)
    if document is None:
        return error("Document not found.", 404)
    return JsonResponse(
        {
            "id": str(document.id),
            "status": document.status,
            "error_message": document.error_message,
        }
    )


@require_GET
def ingestion_stats(request):
    try:
        rows = Document.objects.order_by().values("status").annotate(total=Count("id"))
        by_status = {value: 0 for value in Document.Status.values}
        by_status.update({row["status"]: row["total"] for row in rows})
    except DatabaseError:
        logger.exception("Could not build statistics")
        return error("Database unavailable.", 503)

    try:
        total_chunks = get_collection().count()
    except Exception:
        logger.exception("Could not count chunks")
        total_chunks = None

    return JsonResponse(
        {
            "total_documents": sum(by_status.values()),
            "by_status": by_status,
            "total_chunks": total_chunks,
            "vector_store": "unavailable" if total_chunks is None else "connected",
        }
    )


@require_http_methods(["GET", "PATCH", "DELETE"])
def document_detail(request, document_id):
    if request.method != "GET":
        denied = admin_error(request)
        if denied:
            return denied
    try:
        if request.method == "DELETE":
            return delete_document(document_id)
        if request.method == "PATCH":
            return update_title(request, document_id)
        document = Document.objects.filter(pk=document_id).first()
        if document is None:
            return error("Document not found.", 404)
        return JsonResponse(document.to_dict())
    except DatabaseError:
        logger.exception("Database error for document %s", document_id)
        return error("Database unavailable.", 503)
    except OSError:
        logger.exception("Could not delete the file of document %s", document_id)
        return error("Could not delete the stored file.", 500)


def update_title(request, document_id):
    try:
        data = TitleUpdate.model_validate_json(request.body)
    except ValidationError:
        return error("Send a 'title' of up to 255 characters.", 400)

    with transaction.atomic():
        document = Document.objects.select_for_update().filter(pk=document_id).first()
        if document is None:
            return error("Document not found.", 404)
        if document.status == Document.Status.PROCESSING:
            return error("Document is being processed. Try again later.", 409)
        try:
            collection = get_collection()
            found = collection.get(where={"document_id": str(document.id)})
            title = data.title or document.name
            metadatas = [{**m, "document_title": title} for m in found["metadatas"]] # type: ignore
            for start in range(0, len(found["ids"]), 100):
                collection.update(
                    ids=found["ids"][start : start + 100],
                    metadatas=metadatas[start : start + 100], # type: ignore
                )
        except Exception:
            logger.exception("Could not update vectors of %s", document_id)
            return error("Vector store unavailable. Nothing was changed.", 503)
        document.title = data.title
        document.save(update_fields=["title"])

    return JsonResponse(document.to_dict())


def delete_document(document_id):
    with transaction.atomic():
        document = Document.objects.select_for_update().filter(pk=document_id).first()
        if document is None:
            return error("Document not found.", 404)
        if document.status == Document.Status.PROCESSING:
            return error("Document is being processed. Try again later.", 409)
        try:
            get_collection().delete(where={"document_id": str(document.id)})
        except Exception:
            logger.exception("Could not delete vectors of %s", document_id)
            return error("Vector store unavailable. Nothing was deleted.", 503)
        if document.file_path:
            default_storage.delete(document.file_path)
        document.delete()

    return JsonResponse({"message": "Document deleted."})