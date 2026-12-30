from itertools import zip_longest

from django.conf import settings

from documents.ingestion.resources import get_collection, get_embedder
from documents.models import Document


def active_filter():
    """Search only the verified, active version of each document."""
    versions = list(
        Document.objects.exclude(active_ingestion_id="").values_list(
            "active_ingestion_id", "id"
        )
    )
    older = Document.objects.filter(
        status=Document.Status.COMPLETED, active_ingestion_id=""
    ).values_list("id", flat=True)

    clauses = [
        {"$and": [{"document_id": str(pk)}, {"ingestion_id": version}]}
        for version, pk in versions
    ]
    older_ids = [str(pk) for pk in older]
    if older_ids:
        clauses.append({"document_id": {"$in": older_ids}}) # type: ignore
    if len(clauses) > 1:
        return {"$or": clauses}
    return clauses[0] if clauses else None


def spread_across_documents(matches, limit):
    """Take each document's best chunk first, then second best, and so on."""
    groups = {}
    for match in matches:  # already ordered best first
        groups.setdefault(match["metadata"]["document_id"], []).append(match)
    ordered = [
        match
        for round_ in zip_longest(*groups.values())
        for match in round_
        if match is not None
    ]
    return ordered[:limit]


def retrieve(question):
    where = active_filter()
    if where is None:
        return []

    result = get_collection().query(
        query_embeddings=[get_embedder().embed_query(question)],
        n_results=settings.RAG_TOP_K * 3,
        where=where, # type: ignore
        include=["documents", "metadatas", "distances"],
    )
    rows = zip(
        result["documents"][0], result["metadatas"][0], result["distances"][0] # type: ignore
    )
    matches = [
        {"text": text, "metadata": metadata, "distance": round(distance, 4)}
        for text, metadata, distance in rows
        if distance <= settings.RAG_MAX_DISTANCE
    ]
    return spread_across_documents(matches, settings.RAG_TOP_K)