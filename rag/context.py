from django.conf import settings


def build_context(chunks):
    blocks, sources, size = [], [], 0
    for chunk in chunks:
        label = f"S{len(sources) + 1}"
        metadata = chunk["metadata"]
        block = f"[{label}] {metadata['source']}\n{chunk['text']}"
        if size + len(block) > settings.RAG_MAX_CONTEXT_CHARS:
            break
        blocks.append(block)
        size += len(block)
        sources.append(
            {
                "label": label,
                "document_id": metadata["document_id"],
                "document_name": metadata["document_name"],
                "page_number": metadata["page_number"],
                "chunk_id": metadata["chunk_id"],
                "distance": chunk["distance"],
            }
        )
    return "\n\n".join(blocks), sources