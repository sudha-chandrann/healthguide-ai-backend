# HealthGuide AI: Backend

A health information assistant that answers from uploaded medical PDFs and cites
the document and page. It does **not** diagnose or prescribe.

## Stack
Django, PostgreSQL, LangChain, LangGraph, ChromaDB, all-MiniLM-L6-v2,
Groq (`openai/gpt-oss-120b`), pypdf and PyMuPDF.

## Structure
```
backend/
├── manage.py
├── config/      settings and main URLs
├── core/        health check and permissions
├── account/     register, login, logout
├── documents/   upload, management, ingestion worker
└── rag/         retrieval, answers, chat
```

## Setup (Ubuntu/WSL)
```bash
sudo apt install -y python3 python3-venv python3-pip postgresql curl
cd ~/healthguide-ai/backend
python3 -m venv .venv
source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
sudo service postgresql start
sudo -u postgres createuser --pwprompt --createdb healthguide_user
sudo -u postgres createdb -O healthguide_user healthguide_db
```

### requirements.txt
```
Django>=5.2,<6.0
psycopg[binary]>=3.2,<4.0
python-dotenv>=1.0,<2.0
pydantic>=2.7,<3.0
pypdf>=5.0,<7.0
PyMuPDF>=1.24.3,<2.0
langchain-core>=1.0,<2.0
langchain-community>=0.4,<1.0
langchain-text-splitters>=1.0,<2.0
langchain-huggingface>=1.0,<2.0
langchain-groq>=1.1,<2.0
langgraph>=1.0,<2.0
sentence-transformers>=5.0,<6.0
chromadb>=1.0,<2.0
```

### .env (never commit)
```
DJANGO_SECRET_KEY=a-long-random-string
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost
DB_NAME=healthguide_db
DB_USER=healthguide_user
DB_PASSWORD=your_db_password
DB_HOST=127.0.0.1
DB_PORT=5432
GROQ_API_KEY=your_groq_key
GROQ_MODEL=openai/gpt-oss-120b
```

Optional: `RAG_TOP_K` (5), `RAG_MAX_DISTANCE` (0.6),
`RAG_MAX_CONTEXT_CHARS` (6000), `MAX_UPLOAD_SIZE_MB` (20).

### Database
```bash
python manage.py makemigrations documents rag
python manage.py migrate
python manage.py createsuperuser   # admin account
```

## Run
Start in this order, each in its own terminal, from `backend/` with `.venv` active.
```bash
chroma run --path ./chroma_data --port 8001
python manage.py runserver
python manage.py ingest_worker      # run only one
```

## Ingestion
```
upload (validate, reject duplicates) → pending → worker:
load_pdf → extract_text (+ tables) → clean_text → split_text (1000/200)
→ embed_chunks → store_chunks (verify) → mark_completed
any error → mark_failed
```
Each chunk keeps the document ID, name, title, page number, chunk ID and source.
During re-processing, the old version stays searchable until the new one is verified.

```bash
python manage.py reingest DOCUMENT_ID
```

## Retrieval and chat
```
message → router
  general (greetings, "who are you") → short reply, no search
  health → rewrite follow-up → search all documents → drop weak matches
         → Groq answer → check citations → answer with pages
         → or "not enough evidence"
```
Chats and messages are saved in PostgreSQL. The last 10 messages give context.

## API (under `/api/`)
| Method | URL | Access |
|---|---|---|
| GET | `health/` | Anyone |
| POST | `auth/register/`, `auth/login/`, `auth/logout/` | Anyone |
| GET | `auth/me/` | Anyone |
| GET | `documents/`, `documents/stats/` | Anyone |
| GET | `documents/<id>/`, `documents/<id>/status/` | Anyone |
| POST | `documents/upload/` | Admin |
| PATCH, DELETE | `documents/<id>/` | Admin |
| POST | `rag/ask/`, `rag/retrieve/` | Logged in |
| GET, POST | `rag/chats/` | Logged in |
| GET, PATCH, DELETE | `rag/chats/<id>/` | Owner |
| POST | `rag/chats/<id>/messages/` | Owner |

POST, PATCH and DELETE need a CSRF token, except `rag/ask/` and `rag/retrieve/`
if they are still marked `csrf_exempt`.

## Tests
```bash
python manage.py test core account documents rag
```
AI models are faked in tests, so also try a real PDF and question.

## Troubleshooting
| Problem | Fix |
|---|---|
| `column ... does not exist` | `makemigrations`, then `migrate` |
| `Connection refused` on 8001 | Start ChromaDB |
| Documents completed but 0 chunks | Start ChromaDB from `backend/`, then `reingest` |
| `model_not_found` | Check `GROQ_MODEL` holds only the model name |
| `output_parse_failed` | Send again and check the log |
| Scanned PDF fails | OCR isn't supported |

## Limitations
- Local development only. Before deploying, add HTTPS, `DEBUG=False` and rate limiting.
- Questions and retrieved text go to Groq. Don't enter private patient data.
- Check doses and tables against the original PDF.