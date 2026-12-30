import logging

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from pydantic import ValidationError

from .context import build_context
from .graph import qa_graph
from .retriever import retrieve
from .schemas import QuestionRequest
from core.permissions import login_required_json
logger = logging.getLogger(__name__)

DISCLAIMER = (
    "General information only, not medical advice. "
    "In an emergency, contact local emergency services."
)
BAD_REQUEST = "Send JSON with a 'question' of 3 to 1000 characters."


@csrf_exempt
@require_POST
@login_required_json
def retrieve_view(request):
    try:
        data = QuestionRequest.model_validate_json(request.body)
    except ValidationError:
        return JsonResponse({"error": BAD_REQUEST}, status=400)
    try:
        context, sources = build_context(retrieve(data.question))
    except Exception:
        logger.exception("Retrieval failed")
        return JsonResponse({"error": "Retrieval is unavailable."}, status=503)
    return JsonResponse(
        {"found": bool(sources), "sources": sources, "context": context}
    )


@csrf_exempt
@require_POST
@login_required_json
def ask_view(request):
    try:
        data = QuestionRequest.model_validate_json(request.body)
    except ValidationError:
        return JsonResponse({"error": BAD_REQUEST}, status=400)
    try:
        state = qa_graph.invoke({"question": data.question})
    except Exception:
        logger.exception("Question answering failed")
        return JsonResponse(
            {"error": "The assistant is unavailable. Try again later."}, status=503
        )
    return JsonResponse(
        {
            "answered": state["answered"],
            "answer": state["answer"],
            "citations": state["citations"],
            "disclaimer": DISCLAIMER,
        }
    )