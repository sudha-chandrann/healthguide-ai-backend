from django.urls import path

from . import upload_views, views

urlpatterns = [
    path("", views.document_list, name="document-list"),
    path("upload/", upload_views.upload_document, name="document-upload"),
    path("stats/", views.ingestion_stats, name="document-stats"),
    path("<uuid:document_id>/", views.document_detail, name="document-detail"),
    path(
        "<uuid:document_id>/status/", views.document_status, name="document-status"
    ),
]