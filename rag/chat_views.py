import logging

from django.db import DatabaseError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from pydantic import ValidationError

from core.permissions import login_required_json

from .chat_graph import chat_graph
from .models import Chat
from .schemas import ChatMessageRequest, RenameChat

logger = logging.getLogger(__name__)
MEMORY = 10  # earlier messages sent to the model


def error(message, status):
    return JsonResponse({"error": message}, status=status)


def own_chat(request, chat_id):
    """Users can only reach their own chats."""
    return Chat.objects.filter(pk=chat_id, user=request.user).first()


@require_http_methods(["GET", "POST"])
@login_required_json
def chats(request):
    if request.method == "POST":
        return JsonResponse(Chat.objects.create(user=request.user).to_dict(), status=201)
    items = Chat.objects.filter(user=request.user).order_by("-updated_at", "-id")
    return JsonResponse({"results": [chat.to_dict() for chat in items]})


@require_http_methods(["GET", "PATCH", "DELETE"])
@login_required_json
def chat_detail(request, chat_id):
    chat = own_chat(request, chat_id)
    if chat is None:
        return error("Chat not found.", 404)

    if request.method == "DELETE":
        chat.delete()
        return JsonResponse({"message": "Chat deleted."})

    if request.method == "PATCH":
        try:
            chat.title = RenameChat.model_validate_json(request.body).title
        except ValidationError:
            return error("The title must be 1 to 80 characters.", 400)
        chat.save(update_fields=["title"])
        return JsonResponse(chat.to_dict())

    messages = [m.to_dict() for m in chat.messages.order_by("id")] # type: ignore
    return JsonResponse({**chat.to_dict(), "messages": messages})


@require_POST
@login_required_json
def send_message(request, chat_id):
    chat = own_chat(request, chat_id)
    if chat is None:
        return error("Chat not found.", 404)
    try:
        text = ChatMessageRequest.model_validate_json(request.body).question
    except ValidationError:
        return error("Send a message of 1 to 1000 characters.", 400)

    try:
        earlier = list(chat.messages.order_by("-id")[: MEMORY + 1])[::-1] # type: ignore
        # A retry after a failure reuses the question that was already saved.
        last = earlier[-1] if earlier else None
        if last and last.role == "user" and last.content == text:
            earlier.pop()
        else:
            chat.messages.create(role="user", content=text) # type: ignore
        chat.title = chat.title or text[:80]
        chat.updated_at = timezone.now()
        chat.save(update_fields=["title", "updated_at"])

        state = chat_graph.invoke(
            {
                "message": text,
                "history": [(m.role, m.content) for m in earlier[-MEMORY:]],
            }
        )
        reply = chat.messages.create( # type: ignore
            role="assistant", content=state["answer"], citations=state["citations"]
        )
    except DatabaseError:
        logger.exception("Chat database error")
        return error("Could not save the chat.", 503)
    except Exception:  # Groq, ChromaDB and embedding errors differ in type
        logger.exception("Chat failed")
        return error("The assistant is unavailable. Please send it again.", 503)

    return JsonResponse(reply.to_dict())