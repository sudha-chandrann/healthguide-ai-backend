from django.urls import path

from . import chat_views, views

urlpatterns = [
    path("retrieve/", views.retrieve_view, name="rag-retrieve"),
    path("ask/", views.ask_view, name="rag-ask"),
    path("chats/", chat_views.chats, name="chat-list"),
    path("chats/<int:chat_id>/", chat_views.chat_detail, name="chat-detail"),
    path(
        "chats/<int:chat_id>/messages/",
        chat_views.send_message,
        name="chat-send",
    ),
]