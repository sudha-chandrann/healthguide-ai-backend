import logging

from django.db import DatabaseError
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from pydantic import ValidationError

from core.permissions import admin_only

from .schemas import UploadForm
from .services import DuplicateDocument, InvalidPDF, read_valid_pdf, save_document

logger = logging.getLogger(__name__)


@require_POST
@admin_only
def upload_document(request):
    upload = request.FILES.get("file")
    if upload is None:
        return JsonResponse({"error": "Send a PDF in the 'file' field."}, status=400)

    try:
        form = UploadForm(title=request.POST.get("title", ""))
    except ValidationError:
        return JsonResponse({"error": "Title is too long."}, status=400)

    try:
        content = read_valid_pdf(upload)
        document = save_document(upload.name, form.title, content)
    except InvalidPDF as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status)
    except DuplicateDocument as exc:
        return JsonResponse(
            {"error": str(exc), "document_id": str(exc.document.id)}, status=409
        )
    except (DatabaseError, OSError):
        logger.exception("Upload failed")
        return JsonResponse({"error": "Could not save the document."}, status=500)

    return JsonResponse(document.to_dict(), status=201)