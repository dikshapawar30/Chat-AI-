# src/server.py
# Load .env before anything that imports src.database
from dotenv import load_dotenv
load_dotenv()

import os
import logging
from typing import List, Dict
import datetime
import requests

from fastapi import FastAPI, UploadFile, File, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import re
import heapq

# new config (can be tuned via env)
TOP_K = int(os.getenv("RAG_TOP_K", "10"))               # increase number of retrieved chunks
DISTANCE_THRESHOLD = float(os.getenv("RAG_DISTANCE_THRESHOLD", "0.75"))  # lower -> more permissive
SYNTH_MAX_SENTENCES = int(os.getenv("SYNTH_MAX_SENTENCES", "4"))  # how many sentences to return
SYNTH_MIN_WORDS = int(os.getenv("SYNTH_MIN_WORDS", "20"))  # minimal words for synth answer to be considered OK


# Import database getters (these are callables that return pymongo Collection)
from src.database import (
    files_collection,
    records_collection,
    token_usage_collection,
    admin_settings_collection,
    ensure_indexes,
)

# Import utils
from src.utils import (
    reset_index,
    add_file_to_index,
    search_similar,
    top_context,
    _ensure_chroma,
)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("rag-server")

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini").strip()

if not OPENROUTER_API_KEY:
    log.warning("OPENROUTER_API_KEY is missing. Put it in your .env file.")

app = FastAPI(title="RAG Chatbot API (OpenRouter)")

# CORS
_raw = os.getenv("FRONTEND_ORIGINS", "http://localhost:3000")
ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in _raw.split(",") if o.strip()]
allow_credentials = True
if "*" in ALLOWED_ORIGINS:
    allow_credentials = False
    ALLOWED_ORIGINS = ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

 

UPLOADS_DIR = os.getenv("UPLOADS_DIR", "uploads")
os.makedirs(UPLOADS_DIR, exist_ok=True)

class ChatIn(BaseModel):
    question: str


def call_openrouter(messages: List[Dict[str, str]]) -> str:
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"}
    payload = {"model": OPENROUTER_MODEL, "messages": messages}
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=90)
        if r.status_code >= 400:
            try:
                err = r.json()
            except Exception:
                err = {"error": r.text}
            raise RuntimeError(f"OpenRouter error {r.status_code}: {err}")
        data = r.json()
        return data["choices"][0]["message"]["content"]
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"Network error contacting OpenRouter: {e}") from e

_sentence_split_re = re.compile(r'(?<=[.!?])\s+')

def split_sentences(text: str) -> List[str]:
    """Rudimentary sentence splitter (keeps punctuation)."""
    if not text:
        return []
    return [s.strip() for s in _sentence_split_re.split(text) if s.strip()]

def score_sentence_for_question(sent: str, question_words: List[str]) -> int:
    """Score sentence by how many question keywords it contains (simple overlap)."""
    s = re.sub(r'[^\w\s]', ' ', sent.lower())
    tokens = set(t for t in s.split() if t)
    score = sum(1 for w in question_words if w in tokens)
    return score

def synthesize_answer_from_context(context: str, question: str, max_sentences: int = SYNTH_MAX_SENTENCES) -> str:
    """
    Simple extractive synthesizer:
    - split context into sentences
    - compute keyword overlap with question
    - select top-scoring sentences (score>0) up to max_sentences
    - if no sentence matches, return the beginning of context trimmed
    """
    if not context:
        return ""

    # build question keywords: filter stop-ish tiny words (length <= 3) and duplicates
    qtokens = [w.lower() for w in re.findall(r'\w+', question) if len(w) > 3]
    if not qtokens:
        qtokens = [w.lower() for w in re.findall(r'\w+', question)]

    # sentence candidates
    sents = split_sentences(context)
    if not sents:
        return ""

    # score each sentence
    scored = []
    for i, s in enumerate(sents):
        sc = score_sentence_for_question(s, qtokens)
        # also give a small boost for longer sentences so we avoid tiny fragments
        sc = sc * 10 + min(len(s.split()), 50)
        scored.append((sc, i, s))

    # pick top sentences by score
    top = heapq.nlargest(max_sentences, scored, key=lambda x: (x[0], -x[1]))
    # keep their original order
    top_sorted = sorted(top, key=lambda x: x[1])
    out_sents = [t[2] for t in top_sorted if t[0] > 0]

    if out_sents:
        res = " ".join(out_sents).strip()
        return res

    # fallback: take first N sentences from context truncated to reasonable length
    fallback = " ".join(sents[:max_sentences]).strip()
    return fallback

@app.get("/")
def root():
    return {"ok": True, "message": "RAG API up (OpenRouter)", "model": OPENROUTER_MODEL}


@app.post("/reset")
def reset():
    reset_index()
    return {"status": "ok", "message": "Index reset."}


@app.post("/upload")
async def upload(files: List[UploadFile] = File(...), reset_before: bool = Query(False)):
    if reset_before:
        reset_index()

    uploaded, total_chunks = [], 0
    for f in files:
        filename = f.filename
        save_path = os.path.join(UPLOADS_DIR, filename)
        with open(save_path, "wb") as buf:
            buf.write(await f.read())

        try:
            n = add_file_to_index(save_path)
            uploaded.append({"filename": filename, "chunks": n})
            total_chunks += n
        except Exception as e:
            log.exception("Error indexing file %s: %s", filename, e)
            uploaded.append({"filename": filename, "error": str(e)})

    return {"uploaded": uploaded, "total_chunks": total_chunks}
@app.post("/reindex")
def reindex(reset_first: bool = True, allowed_exts: str = ".pdf,.docx,.txt,.csv,.xlsx"):
    """
    Reset the index and re-ingest all files currently in UPLOADS_DIR.

    - reset_first: if True (default) call reset_index() to clear chroma + chunks manifest.
    - allowed_exts: comma-separated list of allowed extensions (default common docs).
    """
    allowed = {e.strip().lower() if e.strip().startswith(".") else f".{e.strip().lower()}" for e in allowed_exts.split(",")}
    results = {}
    total_chunks = 0

    if reset_first:
        try:
            reset_index()
            log.info("Index reset via /reindex endpoint.")
        except Exception as e:
            log.exception("reset_index() failed during /reindex: %s", e)
            return {"ok": False, "error": f"reset_index failed: {e}"}

    # list files in UPLOADS_DIR
    try:
        all_files = sorted(os.listdir(UPLOADS_DIR))
    except Exception as e:
        log.exception("Could not list uploads dir %s: %s", UPLOADS_DIR, e)
        return {"ok": False, "error": f"cannot list uploads dir: {e}"}

    for fname in all_files:
        fp = os.path.join(UPLOADS_DIR, fname)
        if not os.path.isfile(fp):
            continue
        ext = os.path.splitext(fname)[1].lower()
        if ext not in allowed:
            results[fname] = {"status": "skipped", "reason": f"ext {ext} not allowed"}
            continue

        try:
            n = add_file_to_index(fp)  # uses new default chunk_size
            results[fname] = {"status": "indexed", "chunks": n}
            total_chunks += int(n)
        except Exception as e:
            log.exception("Failed to index %s during /reindex: %s", fp, e)
            results[fname] = {"status": "error", "error": str(e)}

    return {"ok": True, "total_files_processed": len(results), "total_chunks": total_chunks, "results": results}

@app.post("/chat")
def chat(body: ChatIn):
    import re
    import heapq
    import statistics
    from typing import Any, List, Dict

    # Tunables (env override)
    TOP_K = int(os.getenv("RAG_TOP_K", "20"))
    DISTANCE_THRESHOLD = float(os.getenv("RAG_DISTANCE_THRESHOLD", "0.45"))
    HIGH_CONFIDENCE_SIM = float(os.getenv("RAG_HIGH_CONF_SIM", "0.92"))
    LOW_CONFIDENCE_DIST = float(os.getenv("RAG_LOW_CONF_DIST", "0.40"))
    SYNTH_MAX_SENTENCES = int(os.getenv("SYNTH_MAX_SENTENCES", "5"))
    SYNTH_MIN_WORDS = int(os.getenv("SYNTH_MIN_WORDS", "12"))
    DEBUG = bool(int(os.getenv("RAG_DEBUG", "0")))

    # small sentence splitter for extractive synth
    _sentence_split_re = re.compile(r'(?<=[.!?])\s+')
    def split_sentences(text: str):
        if not text:
            return []
        return [s.strip() for s in _sentence_split_re.split(text) if s.strip()]

    def synthesize_answer_from_context(context: str, question: str, max_sentences: int = SYNTH_MAX_SENTENCES) -> str:
        """Simple keyword-overlap extractive synth (fast, no LLM)."""
        if not context:
            return ""
        qtokens = [w.lower() for w in re.findall(r'\w+', question) if len(w) > 3]
        if not qtokens:
            qtokens = [w.lower() for w in re.findall(r'\w+', question)]
        sents = split_sentences(context)
        if not sents:
            return ""
        scored = []
        for i, s in enumerate(sents):
            s_clean = re.sub(r'[^\w\s]', ' ', s.lower())
            tokens = set(s_clean.split())
            score = sum(1 for w in qtokens if w in tokens)
            # boost for length so we prefer informative sentences
            score = score * 10 + min(len(s.split()), 50)
            scored.append((score, i, s))
        top = heapq.nlargest(max_sentences, scored, key=lambda x: (x[0], -x[1]))
        top_sorted = sorted(top, key=lambda x: x[1])
        out_sents = [t[2] for t in top_sorted if t[0] > 0]
        # dedupe near-duplicate
        seen = set(); uniq = []
        for s in out_sents:
            k = s.lower().strip()
            if k in seen: continue
            seen.add(k); uniq.append(s)
        if uniq:
            return " ".join(uniq).strip()
        return " ".join(sents[:max_sentences]).strip()

    # start
    q = (body.question or "").strip()
    if not q:
        return {"answer": "Please type a question.", "sources": []}

    # quick polite short-circuits
    if q.lower() in {"hi", "hello", "hey", "thanks", "thank you"}:
        return {"answer": "Hi! Ask me something from your uploaded documents.", "sources": []}

    # 1) retrieve candidates from Chroma
    try:
        search = search_similar(q, top_k=TOP_K)
        matches = search.get("matches", []) or []
    except Exception as e:
        log.exception("Chroma search error: %s", e)
        matches = []

    # 2) normalize scoring (some chroma versions return 'distance' (lower better) or 'score'/'similarity' (higher better))
    def get_score_val(m: Dict[str, Any]) -> float | None:
        s = m.get("distance", None)
        if s is None:
            s = m.get("score", None)
        if s is None:
            s = m.get("similarity", None)
        try:
            return float(s)
        except Exception:
            return None

    # collect numeric scores for heuristics
    raw_scores = [get_score_val(m) for m in matches]
    numeric_scores = [s for s in raw_scores if isinstance(s, (int, float))]

    comparator = "distance"  # default lower-is-better
    stats = {}
    if numeric_scores:
        stats["min"] = min(numeric_scores); stats["max"] = max(numeric_scores)
        stats["median"] = float(statistics.median(numeric_scores))
        if stats["median"] > 1.0:
            comparator = "similarity"

    # 3) order matches best-first according to comparator
    if comparator == "distance":
        ordered = sorted(matches, key=lambda m: (get_score_val(m) if get_score_val(m) is not None else float("inf")))
    else:
        ordered = sorted(matches, key=lambda m: (-(get_score_val(m) if get_score_val(m) is not None else float("-inf"))))

    # 4) group by filename to detect dominant file
    from collections import defaultdict, Counter
    groups = defaultdict(list)
    top_n = min(len(ordered), max(5, TOP_K//2))
    top_candidates = ordered[:top_n]
    for m in top_candidates:
        meta = m.get("metadata") or {}
        fname = meta.get("filename") or "unknown"
        groups[fname].append(m)

    # compute dominance metrics
    file_scores = []
    for fname, items in groups.items():
        vals = [get_score_val(x) for x in items if get_score_val(x) is not None]
        avg = float(sum(vals)/len(vals)) if vals else None
        file_scores.append({"filename": fname, "count": len(items), "avg": avg})

    # choose dominant file if it contributes >= 60% of top_candidates OR has best avg significantly
    dominant_file = None
    if top_candidates:
        counts = {fs["filename"]: fs["count"] for fs in file_scores}
        most_common_fname, most_count = max(counts.items(), key=lambda x: x[1])
        if most_count / len(top_candidates) >= 0.60:
            dominant_file = most_common_fname
        else:
            # alternative: choose file with best avg depending on comparator
            # (distance -> lower better; similarity -> higher better)
            best = None
            for fs in file_scores:
                if fs["avg"] is None:
                    continue
                if best is None:
                    best = fs
                else:
                    if comparator == "distance":
                        if fs["avg"] < best["avg"]:
                            best = fs
                    else:
                        if fs["avg"] > best["avg"]:
                            best = fs
            # require at least 2 chunks and reasonable avg threshold
            if best and best["count"] >= max(1, int(0.15 * len(top_candidates))):
                dominant_file = best["filename"]

    # Build context: if we have a dominant_file, prefer chunks only from that file
    chosen_file_chunks = []
    if dominant_file:
        chosen_file_chunks = groups.get(dominant_file, [])
    # fallback: use top_for_context (mix) — but we'll try to synth from dominant first
    use_top_n = min(len(ordered), max(3, TOP_K // 2))
    top_for_context = ordered[:use_top_n]
    # context_all = combined context of top_for_context
    context_all, sources_all = top_context(top_for_context, max_chars=3000)

    # if dominant file exists build that file-only context
    if chosen_file_chunks:
        context_dom, sources_dom = top_context(chosen_file_chunks, max_chars=3000)
    else:
        context_dom, sources_dom = "", []

    # 5) Try extractive synth from dominant file context first (no LLM)
    answer = ""
    used_from_openrouter = False
    enhanced_sources = []

    if context_dom:
        synth = synthesize_answer_from_context(context_dom, q, max_sentences=SYNTH_MAX_SENTENCES)
        if synth and len(synth.split()) >= SYNTH_MIN_WORDS:
            answer = f"Answer (from uploaded documents - {dominant_file}):\n\n{synth}"
            # prepare sources (filename + top pages)
            for m in chosen_file_chunks[:10]:
                meta = m.get("metadata") or {}
                enhanced_sources.append({
                    "id": m.get("id"),
                    "filename": meta.get("filename"),
                    "page": meta.get("page"),
                    "preview": (m.get("content") or "")[:250],
                    "score": get_score_val(m),
                })
            return {"answer": answer, "sources": enhanced_sources}

    # 6) If extractive didn't yield enough, but we have dominant file chunks -> call single LLM with only dominant context
    if chosen_file_chunks:
        context = context_dom or context_all
        try:
            system = (
                "You are a precise assistant. Answer ONLY from the provided context.\n"
                "If context is insufficient, reply exactly with: INSUFFICIENT_CONTEXT.\n"
                "When answering, write in a conversational, chat-like style.\n"
                "Always mention the PDF filename and page number for facts."
            )
            user = f"Context:\n{context}\n\nQuestion: {q}\n\nAnswer in a short, chat-style response and then list the source (filename — page)."
            llm_resp = call_openrouter([{"role": "system", "content": system}, {"role": "user", "content": user}])
            if "INSUFFICIENT_CONTEXT" in (llm_resp or "").upper():
                # fallback: call LLM directly without context (last resort)
                gpt = call_openrouter([{"role": "user", "content": q}])
                answer = f"⚠️ Uploaded documents don't cover this. From OpenRouter:\n\n{gpt}"
                used_from_openrouter = True
                enhanced_sources = []
            else:
                answer = llm_resp.strip()
                # ensure chatty prefix
                if not answer.lower().startswith(("assistant:", "answer:")):
                    answer = "Assistant: " + answer
                # sources: include top chosen_file_chunks' metadata
                for m in chosen_file_chunks[:10]:
                    meta = m.get("metadata") or {}
                    enhanced_sources.append({
                        "id": m.get("id"),
                        "filename": meta.get("filename"),
                        "page": meta.get("page"),
                        "preview": (m.get("content") or "")[:250],
                        "score": get_score_val(m),
                    })
        except Exception as e:
            log.exception("OpenRouter call failed for dominant file: %s", e)
            # fallback to partial context result (if any)
            if context_dom:
                snippet = " ".join(split_sentences(context_dom)[:SYNTH_MAX_SENTENCES])
                answer = f"Answer (from documents - partial):\n\n{snippet}"
            else:
                answer = f"Error contacting OpenRouter: {e}"

        # save record and return
        try:
            records_collection().insert_one({
                "question": q,
                "answer": answer,
                "sources": enhanced_sources,
                "from_openrouter": bool(used_from_openrouter),
                "created_at": datetime.datetime.utcnow(),
            })
        except Exception as e:
            log.warning("Failed to save chat record into Mongo: %s", e)

        resp = {"answer": answer, "sources": enhanced_sources}
        if DEBUG:
            resp["_debug"] = {"dominant_file": dominant_file, "top_candidates_count": len(top_candidates), "stats": stats}
        return resp

    # 7) No dominant file — try extractive synth from combined context
    synth = synthesize_answer_from_context(context_all, q, max_sentences=SYNTH_MAX_SENTENCES)
    if synth and len(synth.split()) >= SYNTH_MIN_WORDS:
        answer = f"Answer (from uploaded documents):\n\n{synth}"
        for m in top_for_context[:10]:
            meta = m.get("metadata") or {}
            enhanced_sources.append({
                "id": m.get("id"),
                "filename": meta.get("filename"),
                "page": meta.get("page"),
                "preview": (m.get("content") or "")[:250],
                "score": get_score_val(m),
            })
        return {"answer": answer, "sources": enhanced_sources}

    # 8) Last resort: single LLM call with combined top context
    if ordered:
        try:
            system = (
                "You are a precise assistant. Answer ONLY from the provided context.\n"
                "If context is insufficient, reply exactly with: INSUFFICIENT_CONTEXT.\n"
                "When answering, write in a conversational, chat-like style.\n"
                "Always mention the PDF filename and page number for facts."
            )
            user = f"Context:\n{context_all}\n\nQuestion: {q}\n\nAnswer in a short, chat-style response and then list the sources with filename and page."
            llm_resp = call_openrouter([{"role": "system", "content": system}, {"role": "user", "content": user}])
            if "INSUFFICIENT_CONTEXT" in (llm_resp or "").upper():
                gpt = call_openrouter([{"role": "user", "content": q}])
                answer = f"⚠️ Uploaded documents don't cover this. From OpenRouter:\n\n{gpt}"
                used_from_openrouter = True
                enhanced_sources = []
            else:
                answer = llm_resp.strip()
                if not answer.lower().startswith(("assistant:", "answer:")):
                    answer = "Assistant: " + answer
                for m in top_for_context[:10]:
                    meta = m.get("metadata") or {}
                    enhanced_sources.append({
                        "id": m.get("id"),
                        "filename": meta.get("filename"),
                        "page": meta.get("page"),
                        "preview": (m.get("content") or "")[:250],
                        "score": get_score_val(m),
                    })
        except Exception as e:
            log.exception("OpenRouter call failed for combined context: %s", e)
            answer = f"Error contacting OpenRouter: {e}"
    else:
        answer = "No relevant documents found."

    # Save record (best-effort)
    try:
        records_collection().insert_one({
            "question": q,
            "answer": answer,
            "sources": enhanced_sources,
            "from_openrouter": bool(used_from_openrouter),
            "created_at": datetime.datetime.utcnow(),
        })
    except Exception as e:
        log.warning("Failed to save chat record into Mongo: %s", e)

    resp = {"answer": answer, "sources": enhanced_sources}
    if DEBUG:
        resp["_debug"] = {"dominant_file": dominant_file, "stats": stats}
    return resp

@app.on_event("startup")
def on_startup():
    # ensure indexes and connectivity
    try:
        ensure_indexes()
        log.info("MongoDB indexes ensured")
    except Exception as e:
        log.warning("ensure_indexes() failed: %s", e)

    try:
        # quick check for collections
        count = files_collection().estimated_document_count()
        log.info("MongoDB collections OK (files count: %s)", count)
    except Exception as e:
        log.warning("Problem accessing Mongo collections: %s", e)

    try:
        _ensure_chroma()
        log.info("Chroma collection ready")
    except Exception as e:
        log.warning("Problem initializing Chroma: %s", e)


    # Initialize Chroma collection
    try:
        _ensure_chroma()
        log.info("Chroma collection ready")
    except Exception as e:
        log.warning("Problem initializing Chroma: %s", e)


# import os
# from typing import List, Dict
# from dotenv import load_dotenv
# import requests

# from fastapi import FastAPI, UploadFile, File, Query
# from fastapi.middleware.cors import CORSMiddleware
# from pydantic import BaseModel
# from src.database import files_collection



# from src.database import (
#     files_collection,
#     records_collection,
#     token_usage_collection,
#     admin_settings_collection,
#     ensure_indexes,
# )

# # utils.py ke functions yahan assume kiye gaye hain
# from src.utils import (
#     reset_index,
#     add_file_to_index,
#     search_similar,
#     top_context,
# )

# # ------------------ Setup ------------------
# load_dotenv()

# OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
# OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini").strip()

# if not OPENROUTER_API_KEY:
#     print("[WARN] OPENROUTER_API_KEY is missing. Put it in your .env file.")

# app = FastAPI(title="RAG Chatbot API (OpenRouter)")

# # app.add_middleware(
# #     CORSMiddleware,
# #     allow_origins=["http://localhost:3000"],  # change if frontend runs elsewhere
# #     allow_credentials=True,
# #     allow_methods=["*"],
# #     allow_headers=["*"],
# # )

# # ........

# from fastapi.middleware.cors import CORSMiddleware
# import os

# # You can override with env: FRONTEND_ORIGINS="http://localhost:3000,http://127.0.0.1:3000,http://172.16.6.148:3000"
# _raw = os.getenv(
#     "FRONTEND_ORIGINS",
#     "http://localhost:3000,http://127.0.0.1:3000,http://172.16.6.148:3000",
# )
# ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in _raw.split(",") if o.strip()]

# # If you really want to allow all in dev, set FRONTEND_ORIGINS="*"
# allow_credentials = True
# if "*" in ALLOWED_ORIGINS:
#     # Starlette does not allow "*" with allow_credentials=True
#     allow_credentials = False
#     ALLOWED_ORIGINS = ["*"]

# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=ALLOWED_ORIGINS,
#     allow_credentials=allow_credentials,
#     allow_methods=["*"],
#     allow_headers=["*"],
#     expose_headers=["*"],
# )


# # ........


# UPLOADS_DIR = "uploads"
# os.makedirs(UPLOADS_DIR, exist_ok=True)

# # ------------------ Schemas ------------------
# class ChatIn(BaseModel):
#     question: str

# # ------------------ OpenRouter ------------------
# def call_openrouter(messages: List[Dict[str, str]]) -> str:
#     """
#     Call OpenRouter's /chat/completions API.
#     """
#     url = "https://openrouter.ai/api/v1/chat/completions"
#     headers = {
#         "Authorization": f"Bearer {OPENROUTER_API_KEY}",
#         "Content-Type": "application/json",
#     }
#     payload = {
#         "model": OPENROUTER_MODEL,
#         "messages": messages,
#     }

#     try:
#         r = requests.post(url, headers=headers, json=payload, timeout=90)
#         if r.status_code >= 400:
#             try:
#                 err = r.json()
#             except Exception:
#                 err = {"error": r.text}
#             raise RuntimeError(f"OpenRouter error {r.status_code}: {err}")
#         data = r.json()
#         return data["choices"][0]["message"]["content"]
#     except requests.exceptions.RequestException as e:
#         raise RuntimeError(f"Network error contacting OpenRouter: {e}") from e


# # ------------------ Routes ------------------
# @app.get("/")
# def root():
#     return {"ok": True, "message": "RAG API up (OpenRouter)", "model": OPENROUTER_MODEL}

# @app.post("/reset")
# def reset():
#     reset_index()
#     return {"status": "ok", "message": "Index reset."}

# @app.post("/upload")
# async def upload(
#     files: List[UploadFile] = File(...),
#     reset_before: bool = Query(False, description="Drop existing index before ingesting"),
# ):
#     if reset_before:
#         reset_index()

#     uploaded, total_chunks = [], 0
#     for f in files:
#         filename = f.filename
#         save_path = os.path.join(UPLOADS_DIR, filename)
#         with open(save_path, "wb") as buf:
#             buf.write(await f.read())

#         try:
#             n = add_file_to_index(save_path)
#             uploaded.append({"filename": filename, "chunks": n})
#             total_chunks += n
#         except ValueError as ve:
#             uploaded.append({"filename": filename, "error": str(ve)})

#     return {"uploaded": uploaded, "total_chunks": total_chunks}




# @app.post("/chat")
# def chat(body: ChatIn):
#     q = (body.question or "").strip()
#     if not q:
#         return {"answer": "Please type a question.", "sources": []}

#     # Retrieve similar chunks
#     search = search_similar(q, top_k=5)
#     matches = search["matches"]

#     relevant = [m for m in matches if m.get("distance", 1.0) <= 0.7]

#     # If nothing relevant in docs → fallback to OpenRouter
#     used_sources = []
#     answer = ""
#     used_from_openrouter = False

#     if not relevant:
#         try:
#             gpt = call_openrouter([{"role": "user", "content": q}])
#             answer = f"⚠️ Uploaded documents don't cover this. From OpenRouter:\n\n{gpt}"
#             used_from_openrouter = True
#             used_sources = []
#         except Exception as e:
#             answer = f"Error contacting OpenRouter: {e}"
#             used_sources = []
#     else:
#         # Build RAG context
#         context, used_sources = top_context(relevant, max_chars=3000)
#         system = (
#             "You are a precise assistant. Answer ONLY from the provided context.\n"
#             "If context is insufficient, reply exactly with: INSUFFICIENT_CONTEXT"
#         )
#         user = f"Context:\n{context}\n\nQuestion: {q}\n\nAnswer in concise bullet points."

#         try:
#             answer = call_openrouter(
#                 [
#                     {"role": "system", "content": system},
#                     {"role": "user", "content": user},
#                 ]
#             )
#         except Exception as e:
#             answer = f"Error contacting OpenRouter: {e}"

#         # Fallback if insufficient
#         if "INSUFFICIENT_CONTEXT" in (answer or "").upper():
#             try:
#                 gpt = call_openrouter([{"role": "user", "content": q}])
#                 answer = (
#                     f"⚠️ Uploaded docs didn't fully cover this. From OpenRouter:\n\n{gpt}"
#                 )
#                 used_from_openrouter = True
#                 used_sources = []
#             except Exception as e:
#                 answer = f"Error contacting OpenRouter: {e}"

#     # --- INSERT CHAT LOG INTO MONGO (minimal, best-effort) ---
#     try:
#         records_collection.insert_one(
#             {
#                 "question": q,
#                 "answer": answer,
#                 "sources": used_sources,
#                 "from_openrouter": bool(used_from_openrouter),
#                 "created_at": datetime.datetime.utcnow(),
#             }
#         )
#     except Exception as e:
#         # don't break API for DB errors; just log
#         print(f"[WARN] Failed to save chat record into Mongo: {e}")

#     return {"answer": answer, "sources": used_sources}

# @app.on_event("startup")
# def on_startup():
#     try:
#         _ = files_collection.estimated_document_count()
#         print("[INFO] MongoDB collections OK")
#     except Exception as e:
#         print(f"[WARN] Problem accessing Mongo collections: {e}")

#     try:
#         _ensure_chroma()
#         print("[INFO] Chroma collection ready")
#     except Exception as e:
#         print(f"[WARN] Problem initializing Chroma: {e}")

