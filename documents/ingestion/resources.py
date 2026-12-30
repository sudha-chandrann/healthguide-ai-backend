from functools import lru_cache

import chromadb
from django.conf import settings
from langchain_huggingface import HuggingFaceEmbeddings


@lru_cache(maxsize=1)
def get_embedder():
    return HuggingFaceEmbeddings(
        model_name=settings.EMBEDDING_MODEL,
        encode_kwargs={"normalize_embeddings": True},
    )


@lru_cache(maxsize=1)
def get_client():
    return chromadb.HttpClient(host=settings.CHROMA_HOST, port=settings.CHROMA_PORT)


def get_collection():
    return get_client().get_or_create_collection(
        settings.CHROMA_COLLECTION, metadata={"hnsw:space": "cosine"}
    )