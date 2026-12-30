import logging
import math
import re
import unicodedata
import uuid
from typing import TypedDict

import pymupdf
from django.core.files.storage import default_storage
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document as Chunk
from langchain_text_splitters import RecursiveCharacterTextSplitter

from ..models import Document
from .resources import get_collection, get_embedder

logger = logging.getLogger(__name__)
BATCH_SIZE = 100
SEPARATORS = [r"\n\n", r"\n", r"(?<=[.!?;])\s+", r" ", r""]
HEADING = re.compile(
    r"^(?:[A-Z][A-Z &/()-]{3,60}"
    r"|(?i:definition|symptoms|signs and symptoms|causes|precautions|prevention"
    r"|treatment|diagnosis|warnings?|when to see a doctor)):?$"
)
# Only replace ligatures. Broad normalisation would turn "m²" into "m2".
LIGATURES = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"})


class IngestionState(TypedDict, total=False):
    document_id: str
    ingestion_id: str
    path: str
    docs: list
    pages: list
    warning: str
    chunks: list
    embeddings: list
    error: str


class IngestionError(Exception):
    """An error whose message is safe to show to the user."""


def load_pdf(state):
    document = Document.objects.get(pk=state["document_id"])
    if not default_storage.exists(document.file_path):
        raise IngestionError("The stored PDF file is missing.")
    path = default_storage.path(document.file_path)
    return {
        "path": path,
        "docs": PyPDFLoader(path).load(),
        "ingestion_id": uuid.uuid4().hex,
    }


def table_to_text(rows, number):
    """Write each row with its column names, so a row makes sense on its own."""
    cells = [[" ".join((c or "").split()) for c in row] for row in rows]
    if len(cells) < 2:
        return ""
    headers = [name or f"Column {i}" for i, name in enumerate(cells[0], 1)]
    lines = []
    for row in cells[1:]:
        pairs = [f"{h}: {v}" for h, v in zip(headers, row) if v]
        if pairs:
            lines.append(f"Table {number} | " + " | ".join(pairs))
    return "\n".join(lines)


def extract_tables(page):
    try:
        found = page.find_tables().tables
        texts = [table_to_text(t.extract(), i) for i, t in enumerate(found, 1)]
        return "\n\n".join(t for t in texts if t)
    except Exception:  # the plain page text is still available
        logger.warning("Table extraction failed on a page", exc_info=True)
        return ""


def extract_text(state):
    pages, no_text, has_images = [], [], False
    with pymupdf.open(state["path"]) as pdf:
        for doc in state["docs"]:
            index = doc.metadata["page"]  # counts from 0
            text = doc.page_content
            if not text.strip():
                no_text.append(index + 1)
                has_images = has_images or bool(pdf[index].get_images())
                continue
            tables = extract_tables(pdf[index])
            pages.append((index + 1, f"{text}\n\n{tables}" if tables else text))

    if not pages:
        if has_images:
            raise IngestionError("This looks like a scanned PDF. It requires OCR.")
        raise IngestionError("The PDF contains no extractable text.")

    warning = ""
    if no_text:
        numbers = ", ".join(map(str, no_text))
        warning = f"No text on page(s) {numbers}. Scanned pages require OCR."
    return {"pages": pages, "warning": warning}


def clean(text):
    text = unicodedata.normalize("NFC", text.translate(LIGATURES))
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u00ad\u200b\ufeff]", "", text)
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)  # rejoin split words
    text = re.sub(r"[^\S\n]+", " ", text)
    lines = []
    for line in (raw.strip() for raw in text.split("\n")):
        if HEADING.match(line):
            lines.append("")  # prefer to split before a heading, not after it
        lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def clean_text(state):
    pages = [(number, clean(text)) for number, text in state["pages"]]
    pages = [(number, text) for number, text in pages if text]
    if not pages:
        raise IngestionError("The PDF contains no extractable text.")
    return {"pages": pages}


def split_text(state):
    document = Document.objects.get(pk=state["document_id"])
    ingestion_id = state["ingestion_id"]
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        separators=SEPARATORS,
        is_separator_regex=True,
    )
    chunks = []
    for page_number, text in state["pages"]:
        pieces = [p.strip() for p in splitter.split_text(text) if p.strip()]
        for index, piece in enumerate(pieces):
            metadata = {
                "document_id": str(document.id),
                "document_name": document.name,
                "document_title": document.title or document.name,
                "page_number": page_number,
                "chunk_id": f"{document.id}:{ingestion_id}:{page_number}:{index}",
                "source": f"{document.name}, page {page_number}",
                "ingestion_id": ingestion_id,
            }
            chunks.append(Chunk(page_content=piece, metadata=metadata))
    if not chunks:
        raise IngestionError("No usable text was found in the PDF.")
    return {"chunks": chunks}


def embed_chunks(state):
    texts = [chunk.page_content for chunk in state["chunks"]]
    if not texts or not all(text.strip() for text in texts):
        raise IngestionError("There is no text to index.")
    try:
        vectors = get_embedder().embed_documents(texts)
    except Exception as exc:
        logger.exception("Embedding failed")
        raise IngestionError("Could not generate embeddings.") from exc

    size = len(vectors[0]) if vectors else 0
    valid = len(vectors) == len(texts) and size > 0 and all(
        len(v) == size and all(math.isfinite(x) for x in v) for v in vectors
    )
    if not valid:
        raise IngestionError("The embeddings were incomplete or invalid.")
    return {"embeddings": vectors}


def version_filter(document_id, ingestion_id):
    return {"$and": [{"document_id": document_id}, {"ingestion_id": ingestion_id}]}


def store_chunks(state):
    chunks, embeddings = state["chunks"], state["embeddings"]
    try:
        collection = get_collection()
        for start in range(0, len(chunks), BATCH_SIZE):
            batch = chunks[start : start + BATCH_SIZE]
            collection.upsert(
                ids=[c.metadata["chunk_id"] for c in batch],
                documents=[c.page_content for c in batch],
                metadatas=[c.metadata for c in batch],
                embeddings=embeddings[start : start + BATCH_SIZE],
            )
        where = version_filter(state["document_id"], state["ingestion_id"])
        stored = set(collection.get(where=where, include=[])["ids"]) # type: ignore
    except Exception as exc:
        logger.exception("Vector storage failed")
        raise IngestionError("Could not save to the search index.") from exc

    if stored != {c.metadata["chunk_id"] for c in chunks}:
        raise IngestionError("The search index did not store every chunk.")
    return {}


def delete_old_vectors(document_id, keep_ids):
    collection = get_collection()
    found = collection.get(where={"document_id": document_id}, include=[])["ids"]
    old = [i for i in found if i not in keep_ids]
    for start in range(0, len(old), BATCH_SIZE):
        collection.delete(ids=old[start : start + BATCH_SIZE])


def mark_completed(state):
    # This single database update is what activates the new version.
    updated = Document.objects.filter(pk=state["document_id"]).update(
        status=Document.Status.COMPLETED,
        active_ingestion_id=state["ingestion_id"],
        error_message=state.get("warning", ""),
    )
    if not updated:
        raise IngestionError("The document no longer exists.")
    try:
        keep = {c.metadata["chunk_id"] for c in state["chunks"]}
        delete_old_vectors(state["document_id"], keep)
    except Exception:  # old vectors are inactive, so this is not a failure
        logger.exception("Could not delete old vectors")
    return {}


def mark_failed(state):
    if state.get("ingestion_id"):
        try:
            where = version_filter(state["document_id"], state["ingestion_id"])
            get_collection().delete(where=where) # type: ignore
        except Exception:
            logger.exception("Could not remove the failed attempt's vectors")

    documents = Document.objects.filter(pk=state["document_id"])
    message = state["error"]
    if documents.exclude(active_ingestion_id="").exists():
        message += " The previous version is still searchable."
    documents.update(status=Document.Status.FAILED, error_message=message)
    return {}