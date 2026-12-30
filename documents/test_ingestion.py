import tempfile
import uuid
from unittest.mock import patch

import chromadb
import pymupdf
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.test import TestCase, override_settings

from rag.retriever import retrieve

from .ingestion import nodes
from .ingestion.graph import ingestion_graph
from .models import Document

NODES = "documents.ingestion.nodes"


def fake_vectors(texts):
    return [[1.0, 0.0, 0.0] for _ in texts]


class IngestionTests(TestCase):
    """Uses a real in-memory ChromaDB and a fake embedding model."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        override = override_settings(MEDIA_ROOT=folder.name)
        override.enable()
        self.addCleanup(override.disable)
        self.collection = chromadb.EphemeralClient().create_collection(uuid.uuid4().hex)
        for target in (NODES, "rag.retriever", "documents.management.commands.reingest"):
            patch(f"{target}.get_collection", return_value=self.collection).start()
        self.embedder = patch(f"{NODES}.get_embedder").start().return_value
        self.embedder.embed_documents.side_effect = fake_vectors
        query = patch("rag.retriever.get_embedder").start().return_value
        query.embed_query.return_value = [1.0, 0.0, 0.0]
        self.addCleanup(patch.stopall)

    def make_document(self, text="Wash your hands."):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            if text:
                page.insert_text((72, 72), text)
            content = pdf.tobytes()
        path = default_storage.save("documents/test.pdf", ContentFile(content))
        return Document.objects.create(name="test.pdf", file_path=path)

    def ingest(self, document):
        ingestion_graph.invoke({"document_id": str(document.id)})
        document.refresh_from_db()
        return document

    def ids(self):
        return set(self.collection.get(include=[])["ids"])

    def test_success_keeps_metadata(self):
        document = self.ingest(self.make_document())
        self.assertEqual(document.status, "completed")
        metadata = self.collection.get()["metadatas"][0] # type: ignore
        self.assertEqual(metadata["page_number"], 1)
        for key in ("document_id", "document_name", "document_title", "chunk_id", "source"):
            self.assertTrue(metadata[key])

    def test_reingest_replaces_old_version(self):
        document = self.ingest(self.make_document())
        first = self.ids()
        call_command("reingest", str(document.id))
        self.ingest(document)
        self.assertEqual(len(self.ids()), 1)
        self.assertNotEqual(self.ids(), first)

    def test_failed_reingest_keeps_old_version(self):
        document = self.ingest(self.make_document())
        first = self.ids()
        call_command("reingest", str(document.id))
        self.embedder.embed_documents.side_effect = RuntimeError("secret detail")
        self.ingest(document)
        self.assertEqual(document.status, "failed")
        self.assertNotIn("secret", document.error_message)
        self.assertEqual(self.ids(), first)
        self.assertEqual(len(retrieve("hands")), 1)

    def test_missing_embedding_stores_nothing(self):
        self.embedder.embed_documents.side_effect = lambda texts: []
        self.assertEqual(self.ingest(self.make_document()).status, "failed")
        self.assertEqual(self.ids(), set())

    def test_partial_insert_is_cleaned_up(self):
        real = self.collection.upsert
        calls = []

        def fail_second(**kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("down")
            real(**kwargs)

        document = self.make_document()
        with patch(f"{NODES}.BATCH_SIZE", 1), patch.object(
            type(self.collection), "upsert", side_effect=fail_second
        ), patch.object(
            nodes.RecursiveCharacterTextSplitter,
            "split_text",
            return_value=["one", "two"],
        ):
            self.ingest(document)
        self.assertEqual(document.status, "failed")
        self.assertEqual(self.ids(), set())

    def test_blank_pdf(self):
        document = self.ingest(self.make_document(""))
        self.assertIn("no extractable text", document.error_message)

    def test_cleaning_keeps_medical_symbols(self):
        text = "Dose ≥ 5 µg/m²  at 38 °C ½ tablet"
        self.assertEqual(nodes.clean(text), "Dose ≥ 5 µg/m² at 38 °C ½ tablet")

    def test_heading_starts_a_paragraph(self):
        cleaned = nodes.clean("Some text.\nSymptoms:\nFever")
        self.assertIn("text.\n\nSymptoms:\nFever", cleaned)

    def test_table_rows_keep_column_names(self):
        text = nodes.table_to_text([["Drug", "Max dose"], ["A", "4 g"]], 1)
        self.assertEqual(text, "Table 1 | Drug: A | Max dose: 4 g")

    def test_ruled_table_is_extracted(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            for y in (100, 130, 160):
                page.draw_line((72, y), (372, y))
            for x in (72, 222, 372):
                page.draw_line((x, 100), (x, 160))
            cells = ((80, 120, "Sign"), (230, 120, "Action"),
                     (80, 150, "Fever"), (230, 150, "Rest"))
            for x, y, value in cells:
                page.insert_text((x, y), value)
            self.assertIn("Sign: Fever | Action: Rest", nodes.extract_tables(page))

    def test_older_document_stays_searchable(self):
        older = Document.objects.create(name="old.pdf", status="completed")
        self.collection.add(
            ids=["old"],
            documents=["Old text"],
            embeddings=[[1.0, 0.0, 0.0]],
            metadatas=[{"document_id": str(older.id)}],
        )
        self.ingest(self.make_document())
        self.assertEqual(len(retrieve("hands")), 2)
        call_command("reingest", str(older.id))
        self.assertEqual(len(retrieve("hands")), 2)