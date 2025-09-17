# src/utils.py
import os
import json
import hashlib
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional
import logging
import pandas as pd
import pdfplumber
import docx
import csv
import chromadb
from chromadb.utils import embedding_functions
from src.database import save_file_record, save_query_record, files_collection, records_collection
import unicodedata
import re

# ----------------------------
# Logging setup
# ----------------------------
log = logging.getLogger(__name__)

LOCAL_MODEL = Path("./models/all-MiniLM-L6-v2")

if LOCAL_MODEL.exists():
    _embedding = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name=str(LOCAL_MODEL)
    )
else:
    _embedding = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name=os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    )
# ----------------------------
# Text cleaning helpers
# ----------------------------
_REPEATED_CHARS_RE = re.compile(r"([A-Za-z0-9])\1{3,}")   # 'aaaa' or '1111'
_LONG_NONALPHA_RE = re.compile(r"([^\w\s])\1{2,}")        # '???', '---'
_MULTISPACE_RE = re.compile(r"\s{2,}")

def clean_text(s: str) -> str:
    """
    Normalize unicode, remove control chars, collapse repeated symbols
    and excessive whitespace. Also handle OCR stutters like 'TThhee' -> 'The'.
    """
    if not s:
        return s
    s = unicodedata.normalize("NFKC", s)
    s = "".join(ch for ch in s if unicodedata.category(ch)[0] != "C")
    s = _LONG_NONALPHA_RE.sub(lambda m: m.group(1), s)
    s = _REPEATED_CHARS_RE.sub(lambda m: m.group(1)*2, s)
    s = re.sub(r'([A-Za-z])\1(?=[A-Za-z])', r'\1', s)
    s = re.sub(r'\(cid:\d+\)', ' ', s)
    s = _MULTISPACE_RE.sub(" ", s)
    return s.strip()

# ----------------------------
# Optional OCR
# ----------------------------
OCR_AVAILABLE = False
try:
    import pytesseract
    from PIL import Image  # noqa: F401
    OCR_AVAILABLE = True
except Exception:
    log.info("pytesseract / PIL not available; OCR disabled.")

# ----------------------------
# Chroma setup
# ----------------------------
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", "chroma_db"))
CHUNKS_JSON = Path(os.getenv("CHUNKS_JSON", "chunks.json"))

_embedding = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name=os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
)

_client: Optional[chromadb.PersistentClient] = None
_collection: Optional[Any] = None

def _ensure_chroma():
    global _client, _collection
    if _client is None:
        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        try:
            _client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        except Exception:
            _client = chromadb.Client()
        log.info("Chroma client initialized")
    if _collection is None:
        try:
            _collection = _client.get_or_create_collection(name="documents", embedding_function=_embedding)
        except TypeError:
            _collection = _client.get_or_create_collection(name="documents")
            try:
                _collection.embedding_function = _embedding
            except Exception:
                pass
        log.info("Chroma collection ready")
    return _collection

def reset_index():
    global _client, _collection
    if CHROMA_DIR.exists():
        import shutil
        shutil.rmtree(CHROMA_DIR)
    if CHUNKS_JSON.exists():
        CHUNKS_JSON.unlink()
    _client = None
    _collection = None
    _ensure_chroma()

# ----------------------------
# Readers
# ----------------------------
def read_txt(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        raw = f.read()
    return clean_text(raw)

def read_docx_text(path: str) -> str:
    d = docx.Document(path)
    raw = "\n".join(p.text for p in d.paragraphs)
    return clean_text(raw)

def read_csv_text(path: str) -> str:
    rows = []
    with open(path, "r", encoding="utf-8", errors="ignore", newline="") as f:
        r = csv.reader(f)
        for row in r:
            rows.append(", ".join(row))
    return clean_text("\n".join(rows))

def read_excel_texts(path: str) -> List[Tuple[str, Dict[str, Any]]]:
    out: List[Tuple[str, Dict[str, Any]]] = []
    xls = pd.read_excel(path, sheet_name=None)
    for sheet_name, df in xls.items():
        if df.empty:
            continue
        text = df.to_csv(sep="\t", index=False)
        text = clean_text(text)
        out.append((text, {"sheet": sheet_name}))
    return out

def read_pdf_page_texts(path: str) -> List[Tuple[str, int]]:
    """
    Extract text from PDF pages. If no text found → OCR fallback (if available).
    """
    pages: List[Tuple[str, int]] = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages):
            t = page.extract_text() or ""
            if not t.strip() and OCR_AVAILABLE:
                try:
                    page_img = page.to_image(resolution=300).original  # high-res for OCR
                    t = pytesseract.image_to_string(page_img) or ""
                except Exception:
                    log.exception("OCR failed for page %d of %s", i + 1, path)
                    t = ""
            t = clean_text(t)
            pages.append((t, i + 1))
    return pages

# ----------------------------
# Chunker
# ----------------------------
def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 200) -> List[str]:
    text = text.strip()
    if not text:
        return []
    chunks: List[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + chunk_size, n)
        part = text[start:end].strip()
        if part:
            chunks.append(part)
        if end == n:
            break
        start = max(0, end - overlap)
    return chunks

# ----------------------------
# Indexing helpers
# ----------------------------
def _load_chunks_json() -> List[Dict[str, Any]]:
    if CHUNKS_JSON.exists():
        if CHUNKS_JSON.stat().st_size == 0:
            return []
        with open(CHUNKS_JSON, "r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                log.warning("chunks.json is invalid or empty, resetting it")
                return []
    return []


def _save_chunks_json(all_docs: List[Dict[str, Any]]):
    with open(CHUNKS_JSON, "w", encoding="utf-8") as f:
        json.dump(all_docs, f, indent=2)

# ----------------------------
# Main indexer
# ----------------------------
def add_file_to_index(path: str, chunk_size: int = 1500, overlap: int = 200) -> int:
    """
    Improved indexer:
    - filters out tiny/noisy chunks
    - dedupes chunks per file using hash
    - batches add to chroma with per-item fallback
    """
    col = _ensure_chroma()
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(path)
    ext = p.suffix.lower()
    base = p.name

    all_docs = _load_chunks_json()
    file_id = hashlib.md5(str(path).encode()).hexdigest()[:10]
    file_entry = {"document_id": file_id, "file_name": base, "path": str(path), "ext": ext, "chunks": []}
    total_chunks = 0
    seen_hashes = set()

    def is_valid_chunk(text: str) -> bool:
        if not text:
            return False
        s = text.strip()
        if len(s) < 40:
            return False
        letters = sum(1 for ch in s if ch.isalpha())
        if letters / max(1, len(s)) < 0.25:
            return False
        return True

    def safe_add(batch_docs, batch_metadatas, batch_ids):
        if not batch_docs:
            return 0
        try:
            col.add(documents=batch_docs, metadatas=batch_metadatas, ids=batch_ids)
            return len(batch_docs)
        except Exception as e:
            log.warning("Chroma batch add failed: %s — falling back to per-item", e)
            added = 0
            for d, m, i_id in zip(batch_docs, batch_metadatas, batch_ids):
                try:
                    col.add(documents=[d], metadatas=[m], ids=[i_id])
                    added += 1
                except Exception:
                    log.exception("Failed to add chunk id %s (maybe duplicate)", i_id)
            return added

    def process_text_chunks(text: str, meta_base: Dict[str, Any], id_fmt: str):
        nonlocal total_chunks
        docs_batch, metas_batch, ids_batch = [], [], []
        BATCH_SIZE = 64
        for i, chunk in enumerate(chunk_text(text, chunk_size=chunk_size, overlap=overlap)):
            chunk_norm = " ".join(chunk.split())
            h = hashlib.sha256(chunk_norm.encode()).hexdigest()
            if h in seen_hashes:
                continue
            if not is_valid_chunk(chunk_norm):
                continue
            seen_hashes.add(h)
            chunk_id = id_fmt.format(i=i + 1)
            metas_batch.append(dict(meta_base))
            docs_batch.append(chunk_norm)
            ids_batch.append(chunk_id)
            file_entry["chunks"].append({"id": chunk_id, **meta_base})
            total_chunks += 1
            if len(docs_batch) >= BATCH_SIZE:
                safe_add(docs_batch, metas_batch, ids_batch)
                docs_batch, metas_batch, ids_batch = [], [], []
        if docs_batch:
            safe_add(docs_batch, metas_batch, ids_batch)

    # ----------------------------
    # Filetype handling
    # ----------------------------
    if ext == ".pdf":
        pages = read_pdf_page_texts(str(p))
        if all(not text.strip() for text, _ in pages):
            log.warning("No text extracted from PDF %s (even after OCR)", base)
        for page_text, page_no in pages:
            meta_base = {"filename": base, "path": str(p), "ext": ext, "page": page_no}
            id_fmt = f"{file_id}_p{page_no}_c{{i}}"
            process_text_chunks(page_text, meta_base, id_fmt)
    elif ext in [".xlsx", ".xls"]:
        sheets = read_excel_texts(str(p))
        for sheet_text, m in sheets:
            sheet = m["sheet"]
            meta_base = {"filename": base, "path": str(p), "ext": ext, "page": None, "sheet": sheet}
            id_fmt = f"{file_id}_sheet_{sheet}_c{{i}}"
            process_text_chunks(sheet_text, meta_base, id_fmt)
    elif ext == ".docx":
        text = read_docx_text(str(p))
        id_fmt = f"{file_id}_docx_c{{i}}"
        process_text_chunks(text, {"filename": base, "path": str(p), "ext": ext, "page": None}, id_fmt)
    elif ext == ".csv":
        text = read_csv_text(str(p))
        id_fmt = f"{file_id}_csv_c{{i}}"
        process_text_chunks(text, {"filename": base, "path": str(p), "ext": ext, "page": None}, id_fmt)
    elif ext == ".txt":
        text = read_txt(str(p))
        id_fmt = f"{file_id}_txt_c{{i}}"
        process_text_chunks(text, {"filename": base, "path": str(p), "ext": ext, "page": None}, id_fmt)
    else:
        raise ValueError(f"Unsupported file type: {ext}")

    all_docs.append(file_entry)
    _save_chunks_json(all_docs)

    try:
        save_file_record(document_id=file_id, file_name=base, ext=ext, chunks=total_chunks, path=str(p))
    except Exception:
        log.exception("Failed to save file record to Mongo for %s", base)

    log.info("Indexed %s -> %d chunks (after filter/dedupe)", base, total_chunks)
    return total_chunks

def add_files_to_index(paths: List[str]) -> Dict[str, Any]:
    results = {}
    for path in paths:
        try:
            count = add_file_to_index(path)
            results[path] = {"status": "ok", "chunks": count}
        except Exception as e:
            log.exception("Error indexing file %s", path)
            results[path] = {"status": "error", "error": str(e)}
    return results

# ----------------------------
# Search helpers
# ----------------------------
def search_similar(query: str, top_k: int = 4) -> Dict[str, Any]:
    col = _ensure_chroma()
    include_try = ["documents", "metadatas", "distances", "ids"]
    include_fallback = ["documents", "metadatas", "distances"]
    try:
        result = col.query(query_texts=[query], n_results=top_k, include=include_try)
    except Exception as e:
        log.debug("Chroma verbose include failed: %s", e)
        try:
            result = col.query(query_texts=[query], n_results=top_k, include=include_fallback)
        except Exception as e2:
            log.exception("Chroma query failed: %s", e2)
            raise
    docs = result.get("documents", [[]])[0]
    metas = result.get("metadatas", [[]])[0]
    dists_candidate = result.get("distances", None) or result.get("scores", None) or result.get("similarities", None)
    if isinstance(dists_candidate, list) and len(dists_candidate) > 0 and isinstance(dists_candidate[0], list):
        dists = dists_candidate[0]
    else:
        dists = [None] * len(docs)
    ids = result.get("ids", [[]])[0] if "ids" in result else [None] * len(docs)
    out = []
    for doc, meta, dist, _id in zip(docs, metas, dists, ids):
        score_val = None
        try:
            score_val = float(dist) if dist is not None else None
        except Exception:
            score_val = None
        out.append({
            "content": doc,
            "metadata": meta,
            "raw_distance": dist,
            "score": score_val,
            "id": _id
        })
    try:
        save_query_record(query=query, results=out)
    except Exception:
        log.exception("Failed to save query results to Mongo")
    log.debug("search_similar returned %d results", len(out))
    return {"matches": out}

def top_context(matches: List[Dict[str, Any]], max_chars: int = 3000) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Build a concatenated context and return a list of source dicts with previews.
    """
    buf: List[str] = []
    used: List[Dict[str, Any]] = []
    total = 0
    for m in matches:
        t = (m.get("content") or "").strip()
        if not t:
            continue
        if total + len(t) > max_chars and total > 0:
            break
        buf.append(t)
        total += len(t)
        meta = (m.get("metadata") or {}) or {}
        score = m.get("distance", m.get("score", None))
        used.append({
            "id": m.get("id"),
            "filename": meta.get("filename", "unknown"),
            "page": meta.get("page", None),
            "sheet": meta.get("sheet", None),
            "path": meta.get("path", None),
            "preview": t[:200],
            "score": score,
        })
    return "\n\n---\n\n".join(buf), used


# import os
# import shutil
# import json
# import hashlib
# from typing import List, Dict, Any, Tuple, Optional

# import pandas as pd
# import pdfplumber
# import docx
# import csv

# import chromadb
# from chromadb.utils import embedding_functions

# from src.database import files_collection, records_collection
# import datetime

# # Optional OCR for scanned PDFs
# try:
#     import pytesseract
#     from PIL import Image  # noqa: F401
#     OCR_AVAILABLE = True
# except Exception:
#     OCR_AVAILABLE = False

# CHROMA_DIR = "chroma_db"
# CHUNKS_JSON = "chunks.json"

# # -------- Embeddings + Chroma --------
# _embedding = embedding_functions.SentenceTransformerEmbeddingFunction(
#     model_name="all-MiniLM-L6-v2"
# )

# _client: Optional[chromadb.PersistentClient] = None
# _collection = None

# def _ensure_chroma():
#     """(Re)initialize persistent client + collection."""
#     global _client, _collection
#     if _client is None:
#         os.makedirs(CHROMA_DIR, exist_ok=True)
#         _client = chromadb.PersistentClient(path=CHROMA_DIR)
#     if _collection is None:
#         _collection = _client.get_or_create_collection(
#             name="documents",
#             embedding_function=_embedding
#         )
#     return _collection

# def reset_index():
#     """Delete embeddings + chunks; start fresh."""
#     global _client, _collection
#     if os.path.exists(CHROMA_DIR):
#         shutil.rmtree(CHROMA_DIR)
#     if os.path.exists(CHUNKS_JSON):
#         os.remove(CHUNKS_JSON)
#     _client = None
#     _collection = None
#     _ensure_chroma()

# # -------- Readers --------
# def read_txt(path: str) -> str:
#     with open(path, "r", encoding="utf-8", errors="ignore") as f:
#         return f.read()

# def read_docx_text(path: str) -> str:
#     d = docx.Document(path)
#     return "\n".join(p.text for p in d.paragraphs)

# def read_csv_text(path: str) -> str:
#     rows = []
#     with open(path, "r", encoding="utf-8", errors="ignore", newline="") as f:
#         r = csv.reader(f)
#         for row in r:
#             rows.append(", ".join(row))
#     return "\n".join(rows)

# def read_excel_texts(path: str) -> List[Tuple[str, Dict[str, Any]]]:
#     """Return list of (text, meta) per sheet."""
#     out: List[Tuple[str, Dict[str, Any]]] = []
#     xls = pd.read_excel(path, sheet_name=None)  # All sheets
#     for sheet_name, df in xls.items():
#         if df.empty:
#             continue
#         text = df.to_csv(sep="\t", index=False)
#         out.append((text, {"sheet": sheet_name}))
#     return out

# def read_pdf_page_texts(path: str) -> List[Tuple[str, int]]:
#     """
#     Return list of (page_text, page_number starting 1).
#     Tries OCR if a page has no text and OCR is available.
#     """
#     pages: List[Tuple[str, int]] = []
#     with pdfplumber.open(path) as pdf:
#         for i, page in enumerate(pdf.pages):
#             t = page.extract_text() or ""
#             if not t.strip() and OCR_AVAILABLE:
#                 try:
#                     page_img = page.to_image(resolution=200).original
#                     t = pytesseract.image_to_string(page_img) or ""
#                 except Exception:
#                     t = ""
#             pages.append((t, i + 1))
#     return pages

# # -------- Chunking --------
# def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 200) -> List[str]:
#     text = text.strip()
#     if not text:
#         return []
#     chunks: List[str] = []
#     start = 0
#     n = len(text)
#     while start < n:
#         end = min(start + chunk_size, n)
#         part = text[start:end].strip()
#         if part:
#             chunks.append(part)
#         if end == n:
#             break
#         start = max(0, end - overlap)
#     return chunks

# # -------- Indexing --------
# def _load_chunks_json() -> List[Dict[str, Any]]:
#     if os.path.exists(CHUNKS_JSON):
#         with open(CHUNKS_JSON, "r") as f:
#             return json.load(f)
#     return []

# def _save_chunks_json(all_docs: List[Dict[str, Any]]):
#     with open(CHUNKS_JSON, "w") as f:
#         json.dump(all_docs, f, indent=2)

# def add_file_to_index(path: str) -> int:
#     """
#     Read file -> chunk -> add to Chroma with metadata.
#     Returns number of chunks added.
#     """
#     col = _ensure_chroma()
#     ext = os.path.splitext(path)[1].lower()
#     base = os.path.basename(path)

#     all_docs = _load_chunks_json()

#     file_id = hashlib.md5(path.encode()).hexdigest()[:10]
#     file_entry = {
#         "document_id": file_id,
#         "file_name": base,
#         "path": path,
#         "ext": ext,
#         "chunks": []
#     }

#     total_chunks = 0

#     if ext == ".pdf":
#         pages = read_pdf_page_texts(path)
#         for page_text, page_no in pages:
#             for i, chunk in enumerate(chunk_text(page_text)):
#                 chunk_id = f"{file_id}_p{page_no}_c{i+1}"
#                 meta = {
#                     "filename": base,
#                     "path": path,
#                     "ext": ext,
#                     "page": page_no
#                 }
#                 col.add(documents=[chunk], metadatas=[meta], ids=[chunk_id])
#                 file_entry["chunks"].append({"id": chunk_id, "page": page_no})
#                 total_chunks += 1

#     elif ext in [".xlsx", ".xls"]:
#         sheets = read_excel_texts(path)
#         for sheet_text, m in sheets:
#             sheet = m["sheet"]
#             for i, chunk in enumerate(chunk_text(sheet_text)):
#                 chunk_id = f"{file_id}_sheet_{sheet}_c{i+1}"
#                 meta = {
#                     "filename": base,
#                     "path": path,
#                     "ext": ext,
#                     "page": None,
#                     "sheet": sheet
#                 }
#                 col.add(documents=[chunk], metadatas=[meta], ids=[chunk_id])
#                 file_entry["chunks"].append({"id": chunk_id, "sheet": sheet})
#                 total_chunks += 1

#     elif ext == ".docx":
#         text = read_docx_text(path)
#         for i, chunk in enumerate(chunk_text(text)):
#             chunk_id = f"{file_id}_docx_c{i+1}"
#             meta = {"filename": base, "path": path, "ext": ext, "page": None}
#             col.add(documents=[chunk], metadatas=[meta], ids=[chunk_id])
#             file_entry["chunks"].append({"id": chunk_id})
#             total_chunks += 1

#     elif ext == ".csv":
#         text = read_csv_text(path)
#         for i, chunk in enumerate(chunk_text(text)):
#             chunk_id = f"{file_id}_csv_c{i+1}"
#             meta = {"filename": base, "path": path, "ext": ext, "page": None}
#             col.add(documents=[chunk], metadatas=[meta], ids=[chunk_id])
#             file_entry["chunks"].append({"id": chunk_id})
#             total_chunks += 1

#     elif ext == ".txt":
#         text = read_txt(path)
#         for i, chunk in enumerate(chunk_text(text)):
#             chunk_id = f"{file_id}_txt_c{i+1}"
#             meta = {"filename": base, "path": path, "ext": ext, "page": None}
#             col.add(documents=[chunk], metadatas=[meta], ids=[chunk_id])
#             file_entry["chunks"].append({"id": chunk_id})
#             total_chunks += 1

#     else:
#         raise ValueError(f"Unsupported file type: {ext}")

#     all_docs.append(file_entry)
#     _save_chunks_json(all_docs)

#     # ✅ MongoDB me file ka record save
#     files_collection.insert_one({
#         "document_id": file_id,
#         "file_name": base,
#         "ext": ext,
#         "chunks": total_chunks,
#         "created_at": datetime.datetime.utcnow()
#     })

#     return total_chunks

# # -------- Multiple Files Indexing --------
# def add_files_to_index(paths: List[str]) -> Dict[str, int]:
#     results = {}
#     for path in paths:
#         try:
#             count = add_file_to_index(path)
#             results[path] = count
#         except Exception as e:
#             results[path] = f"Error: {e}"
#     return results

# # -------- Querying --------
# def search_similar(query: str, top_k: int = 4) -> Dict[str, Any]:
#     col = _ensure_chroma()

#     # Try verbose include list first, fallback if Chroma rejects 'ids'
#     include_try = ["documents", "metadatas", "distances", "ids"]
#     include_fallback = ["documents", "metadatas", "distances"]

#     try:
#         result = col.query(
#             query_texts=[query],
#             n_results=top_k,
#             include=include_try,
#         )
#     except ValueError as ve:
#         msg = str(ve).lower()
#         if "include" in msg or "expected include" in msg or "got ids" in msg:
#             result = col.query(
#                 query_texts=[query],
#                 n_results=top_k,
#                 include=include_fallback,
#             )
#         else:
#             raise

#     out = []
#     docs = result.get("documents", [[]])[0]
#     metas = result.get("metadatas", [[]])[0]
#     dists = result.get("distances", [[]])[0]
#     # ids may be missing depending on chroma version/include used
#     ids = result.get("ids", [[]])[0] if "ids" in result else [None] * len(docs)

#     for doc, meta, dist, _id in zip(docs, metas, dists, ids):
#         out.append({"content": doc, "metadata": meta, "distance": dist, "id": _id})

#     # Save query and results to MongoDB (best-effort)
#     try:
#         records_collection.insert_one({
#             "query": query,
#             "results": out,
#             "created_at": datetime.datetime.utcnow()
#         })
#     except Exception as e:
#         print(f"[WARN] Failed to insert record into Mongo: {e}")

#     return {"matches": out}

#     col = _ensure_chroma()
#     result = col.query(
#         query_texts=[query],
#         n_results=top_k,
#         include=["documents", "metadatas", "distances", "ids"],  # ✅ ids include
#     )

#     out = []
#     docs = result.get("documents", [[]])[0]
#     metas = result.get("metadatas", [[]])[0]
#     dists = result.get("distances", [[]])[0]
#     ids = result.get("ids", [[]])[0]

#     for doc, meta, dist, _id in zip(docs, metas, dists, ids):
#         out.append({"content": doc, "metadata": meta, "distance": dist, "id": _id})

#     # ✅ MongoDB me query + results store
#     records_collection.insert_one({
#         "query": query,
#         "results": out,
#         "created_at": datetime.datetime.utcnow()
#     })

#     return {"matches": out}

# def top_context(matches: List[Dict[str, Any]], max_chars: int = 3000) -> Tuple[str, List[Dict[str, Any]]]:
#     """Concatenate top snippets until max_chars; also collect sources."""
#     buf: List[str] = []
#     used: List[Dict[str, Any]] = []
#     total = 0
#     for m in matches:
#         t = (m["content"] or "").strip()
#         if not t:
#             continue
#         if total + len(t) > max_chars and total > 0:
#             break
#         buf.append(t)
#         total += len(t)
#         meta = m["metadata"] or {}
#         used.append({
#             "filename": meta.get("filename", "unknown"),
#             "page": meta.get("page", None),
#             "sheet": meta.get("sheet", None),
#         })
#     return "\n\n---\n\n".join(buf), used
