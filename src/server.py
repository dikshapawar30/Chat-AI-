# src/server.py
from dotenv import load_dotenv
load_dotenv()

import os
import shutil
import uuid
import logging
import datetime
from pathlib import Path
from typing import List, Dict, Any

import requests
from fastapi import FastAPI, UploadFile, File, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from fastapi import FastAPI, Depends

# create app
app = FastAPI()

@app.get("/")
async def root():
    return {"message": "Backend is running"}

@app.post("/chat")
async def chat_endpoint():
    return {"answer": "This is a test response from FastAPI"}



# Dummy supabase auth dependency for illustration
def supabase_auth_dependency():
    return {"user": "demo"}

@app.post("/chat")
def chat(body: dict, user=Depends(supabase_auth_dependency)):
    return {"message": "Chat received", "body": body, "user": user}



app = FastAPI(title="Chat Backend (dev)")

# --- Pydantic models -------------------------------------------------------
class ChatIn(BaseModel):
    question: str

class ChatOut(BaseModel):
    answer: str
    sources: Optional[List[Dict]] = None

# --- Simple auth dependency (placeholder) ---------------------------------
async def supabase_auth_dependency(authorization: Optional[str] = Header(None)) -> Dict[str, Optional[str]]:
    """
    Minimal placeholder auth dependency:
    - Requires Authorization header ("Bearer <token>")
    - Returns {"token": "<token>"}; replace with real Supabase verification if needed.
    """
    if not authorization:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing Authorization header")
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Authorization header format")
    token = parts[1]
    return {"token": token}

# --- Routes ----------------------------------------------------------------
@app.get("/")
async def root():
    return {"message": "Chat backend running"}

@app.post("/chat", response_model=ChatOut)
async def chat(body: ChatIn, user: Dict = Depends(supabase_auth_dependency)):
    """
    Example /chat endpoint. Replace placeholder logic with your actual
    embedding search + LLM call later.
    """
    q = body.question.strip()
    if not q:
        raise HTTPException(status_code=400, detail="Question is empty")

    # ---- placeholder chat logic ----
    answer = f"I received your question: {q}\n(This is a placeholder answer from backend.)"
    sources = [{"filename": "example.pdf", "page": 2}]

    return ChatOut(answer=answer , sources=sources)



from src.auth_supabase import supabase_auth_dependency

@app.post("/chat")
def chat(body: ChatIn, user=Depends(supabase_auth_dependency)):
    # `user` contains decoded token claims (sub=uid, email etc)
    # you can use user['sub'] as user-id
    ...



# local imports - your utils and DB helpers
from src.utils import reset_index, add_file_to_index, search_similar, top_context, _ensure_chroma
from src.database import (
    files_collection,
    records_collection,
    token_usage_collection,
    admin_settings_collection,
    ensure_indexes,
)

# optional OpenAI for STT
try:
    import openai
except Exception:
    openai = None

# optional local whisper fallback
_WHISPER_AVAILABLE = False
_whisper_model = None
try:
    import whisper
    _WHISPER_AVAILABLE = True
except Exception:
    _WHISPER_AVAILABLE = False

# logging
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("rag-server")

# config from env
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
UPLOADS_DIR = os.getenv("UPLOADS_DIR", "uploads")
Path(UPLOADS_DIR).mkdir(parents=True, exist_ok=True)

# RAG params
TOP_K = int(os.getenv("RAG_TOP_K", "20"))
RAG_DISTANCE_THRESHOLD = float(os.getenv("RAG_DISTANCE_THRESHOLD", "0.45"))
RAG_MAX_CONTEXT_CHARS = int(os.getenv("RAG_MAX_CONTEXT_CHARS", "3000"))
SYNTH_MAX_SENTENCES = int(os.getenv("SYNTH_MAX_SENTENCES", "5"))
SYNTH_MIN_WORDS = int(os.getenv("SYNTH_MIN_WORDS", "12"))
DEBUG = bool(int(os.getenv("RAG_DEBUG", "0")))

if not OPENROUTER_API_KEY:
    log.warning("OPENROUTER_API_KEY missing - chat will fail without it.")

app = FastAPI(title="RAG Chatbot API")

# CORS setup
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

# ---------- helpers ----------

def call_openrouter(messages: List[Dict[str, str]], timeout: int = 90) -> str:
    """
    Call OpenRouter chat completions. Returns assistant text.
    """
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY not configured")

    url = "https://api.openrouter.ai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"}
    payload = {"model": OPENROUTER_MODEL, "messages": messages}
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=timeout)
        r.raise_for_status()
    except requests.RequestException as e:
        log.exception("OpenRouter request failed")
        raise RuntimeError(f"OpenRouter error: {e}")

    data = r.json()
    # expected: choices[0].message.content
    try:
        choice = data.get("choices", [None])[0]
        if not choice:
            raise RuntimeError("OpenRouter returned no choices")
        message = choice.get("message")
        if message and "content" in message:
            return message["content"].strip()
        if "text" in choice:
            return choice["text"].strip()
    except Exception as e:
        log.exception("Unexpected OpenRouter response: %s", data)
        raise RuntimeError("OpenRouter returned unexpected format")
    raise RuntimeError("OpenRouter did not return assistant text")

# STT helpers


async def transcribe_with_openai(tmp_path: Path) -> str:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OPENAI_API_KEY not set")

    url = "https://api.openai.com/v1/audio/transcriptions"
    headers = {"Authorization": f"Bearer {key}"}

    def do_post():
        with open(tmp_path, "rb") as fh:
            files = {"file": (tmp_path.name, fh, "application/octet-stream")}
            data = {"model": "whisper-1"}
            r = requests.post(url, headers=headers, data=data, files=files, timeout=60)
        if r.status_code >= 400:
            raise RuntimeError(f"OpenAI STT error {r.status_code}: {r.text}")
        return r.json().get("text", "")

    return await asyncio.to_thread(do_post)
class ChatIn(BaseModel):
    question: str

# ---------- endpoints ----------

@app.get("/")
def root():
    return {"ok": True, "message": "RAG API up", "model": OPENROUTER_MODEL}

@app.get("/health")
def health():
    return {
        "status": "ok",
        "chroma_dir": os.getenv("CHROMA_DIR", "chroma_db"),
        "uploads_dir": UPLOADS_DIR,
        "openrouter": bool(OPENROUTER_API_KEY),
        "openai_stt": bool(OPENAI_API_KEY),
        "local_whisper": _WHISPER_AVAILABLE,
    }

@app.post("/reset")
def reset():
    try:
        reset_index()
    except Exception as e:
        log.exception("reset_index failed")
        raise HTTPException(status_code=500, detail=f"Reset failed: {e}")
    return {"status": "ok", "message": "Index reset"}

@app.post("/upload")
async def upload(files: List[UploadFile] = File(...), reset_before: bool = Query(False)):
    """
    Upload files (multipart form). Optionally reset index first.
    """
    if reset_before:
        reset_index()

    uploaded = []
    total_chunks = 0
    for f in files:
        safe_name = f"{uuid.uuid4().hex}_{f.filename}"
        dest = Path(UPLOADS_DIR) / safe_name
        try:
            with open(dest, "wb") as out:
                out.write(await f.read())
            n = add_file_to_index(str(dest))
            uploaded.append({"filename": f.filename, "path": str(dest), "chunks": n})
            total_chunks += int(n or 0)
        except Exception as e:
            log.exception("Indexing failed for %s: %s", f.filename, e)
            uploaded.append({"filename": f.filename, "error": str(e)})
    return {"uploaded": uploaded, "total_chunks": total_chunks}

@app.post("/reindex")
def reindex(reset_first: bool = True, allowed_exts: str = ".pdf,.docx,.txt,.csv,.xlsx"):
    allowed = {e.strip().lower() if e.strip().startswith(".") else f".{e.strip().lower()}" for e in allowed_exts.split(",")}
    results = {}
    total_chunks = 0

    if reset_first:
        try:
            reset_index()
        except Exception as e:
            log.exception("reset_index failed")
            return {"ok": False, "error": str(e)}

    try:
        all_files = sorted(os.listdir(UPLOADS_DIR))
    except Exception as e:
        log.exception("Could not list uploads dir %s: %s", UPLOADS_DIR, e)
        return {"ok": False, "error": f"cannot list uploads dir: {e}"}

    for fname in all_files:
        fp = Path(UPLOADS_DIR) / fname
        if not fp.is_file():
            continue
        ext = fp.suffix.lower()
        if ext not in allowed:
            results[fname] = {"status": "skipped", "reason": f"ext {ext} not allowed"}
            continue
        try:
            n = add_file_to_index(str(fp))
            results[fname] = {"status": "indexed", "chunks": n}
            total_chunks += int(n or 0)
        except Exception as e:
            log.exception("Failed to index %s: %s", fp, e)
            results[fname] = {"status": "error", "error": str(e)}

    return {"ok": True, "total_files_processed": len(results), "total_chunks": total_chunks, "results": results}

@app.post("/stt")
async def stt(file: UploadFile = File(...)):
    """
    Accept an audio file (webm/wav/mp3) and return a transcript: {"text": "..."}
    Priority: OpenAI API (if configured) -> local whisper fallback
    """
    suffix = Path(file.filename).suffix or ".webm"
    tmp_name = f"stt_{uuid.uuid4().hex}{suffix}"
    tmp_path = Path(UPLOADS_DIR) / tmp_name
    try:
        with open(tmp_path, "wb") as out:
            out.write(await file.read())
    except Exception as e:
        log.exception("Failed saving audio upload")
        raise HTTPException(status_code=500, detail="Failed to save audio")

    transcript = ""
    try:
        if openai is not None and OPENAI_API_KEY:
            try:
                transcript = await transcribe_with_openai(tmp_path)
            except Exception as e:
                log.warning("OpenAI STT failed: %s", e)
                transcript = ""
        if not transcript and _WHISPER_AVAILABLE:
            try:
                transcript = transcribe_with_local_whisper(tmp_path)
            except Exception as e:
                log.warning("Local whisper failed: %s", e)
                transcript = ""
    finally:
        try:
            tmp_path.unlink()
        except Exception:
            pass

    if not transcript:
        raise HTTPException(status_code=500, detail="Transcription failed. Configure OPENAI_API_KEY or install local whisper.")

    return {"text": transcript}

@app.post("/chat")
def chat(body: ChatIn):
    import statistics
    from collections import defaultdict
    from typing import Any

    q = (body.question or "").strip()
    if not q:
        return {"answer": "Please type a question.", "sources": []}

    # trivials
    if q.lower() in {"hi", "hello", "hey"}:
        return {"answer": "Hi! Ask me something from uploaded documents.", "sources": []}

    # retrieval
    try:
        search = search_similar(q, top_k=TOP_K)
        matches = search.get("matches", []) or []
    except Exception as e:
        log.exception("Chroma search error: %s", e)
        matches = []

    # helper for extracting numeric score
    def get_score_val(m: Dict[str, Any]) -> float | None:
        s = m.get("raw_distance", None)
        if s is None:
            s = m.get("score", None)
        if s is None:
            s = m.get("distance", None)
        if s is None:
            s = m.get("similarity", None)
        try:
            return float(s)
        except Exception:
            return None

    numeric_scores = [get_score_val(m) for m in matches if get_score_val(m) is not None]

    comparator = "distance"
    stats = {}
    if numeric_scores:
        stats["min"] = min(numeric_scores); stats["max"] = max(numeric_scores)
        stats["median"] = float(statistics.median(numeric_scores))
        if stats["median"] > 1.0:
            comparator = "similarity"

    # ordering
    if comparator == "distance":
        ordered = sorted(matches, key=lambda m: (get_score_val(m) if get_score_val(m) is not None else float("inf")))
    else:
        ordered = sorted(matches, key=lambda m: (-(get_score_val(m) if get_score_val(m) is not None else float("-inf"))))

    # group by filename
    groups = defaultdict(list)
    top_n = min(len(ordered), max(5, TOP_K // 2))
    top_candidates = ordered[:top_n]
    for m in top_candidates:
        meta = m.get("metadata") or {}
        fname = meta.get("filename") or "unknown"
        groups[fname].append(m)

    # compute dominance
    file_scores = []
    for fname, items in groups.items():
        vals = [get_score_val(x) for x in items if get_score_val(x) is not None]
        avg = float(sum(vals) / len(vals)) if vals else None
        file_scores.append({"filename": fname, "count": len(items), "avg": avg})

    dominant_file = None
    if top_candidates:
        counts = {fs["filename"]: fs["count"] for fs in file_scores}
        most_common_fname, most_count = max(counts.items(), key=lambda x: x[1])
        if most_count / len(top_candidates) >= 0.60:
            dominant_file = most_common_fname
        else:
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
            if best and best["count"] >= max(1, int(0.15 * len(top_candidates))):
                dominant_file = best["filename"]

    # build contexts
    use_top_n = min(len(ordered), max(3, TOP_K // 2))
    top_for_context = ordered[:use_top_n]
    context_all, sources_all = top_context(top_for_context, max_chars=RAG_MAX_CONTEXT_CHARS)

    chosen_file_chunks = []
    if dominant_file:
        chosen_file_chunks = groups.get(dominant_file, [])
        context_dom, sources_dom = top_context(chosen_file_chunks, max_chars=RAG_MAX_CONTEXT_CHARS)
    else:
        context_dom, sources_dom = "", []

    # 1) try extractive synth from dominant file context
    def synth_from_context(context: str, question: str) -> str:
        # short extractive synthesizer (reuse your logic or a simple method)
        import re, heapq
        sent_re = re.compile(r'(?<=[.!?])\s+')
        sents = [s.strip() for s in sent_re.split(context) if s.strip()]
        if not sents:
            return ""
        qtokens = [w.lower() for w in re.findall(r'\w+', question) if len(w) > 3]
        scored = []
        for i, s in enumerate(sents):
            s_clean = re.sub(r'[^\w\s]', ' ', s.lower())
            tokens = set(s_clean.split())
            score = sum(1 for w in qtokens if w in tokens)
            score = score * 10 + min(len(s.split()), 50)
            scored.append((score, i, s))
        top = heapq.nlargest(SYNTH_MAX_SENTENCES, scored, key=lambda x: (x[0], -x[1]))
        top_sorted = sorted(top, key=lambda x: x[1])
        out = [t[2] for t in top_sorted if t[0] > 0]
        if out:
            # dedupe simple
            seen = set(); uniq = []
            for s in out:
                k = s.lower().strip()
                if k in seen: continue
                seen.add(k); uniq.append(s)
            return " ".join(uniq).strip()
        return " ".join(sents[:SYNTH_MAX_SENTENCES]).strip()

    answer = ""
    enhanced_sources = []
    used_from_openrouter = False

    if context_dom:
        synth = synth_from_context(context_dom, q)
        if synth and len(synth.split()) >= SYNTH_MIN_WORDS:
            answer = f"Answer (from uploaded documents - {dominant_file}):\n\n{synth}"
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

    # 2) if not enough, ask OpenRouter using dominant context (if available) or combined context
    context_to_use = context_dom or context_all
    if context_to_use:
        try:
            system = (
                "You are a precise assistant. Answer ONLY from the provided context.\n"
                "If context is insufficient, reply exactly with: INSUFFICIENT_CONTEXT.\n"
                "When answering, write in a chatty style and include filename and page numbers when citing."
            )
            user = f"Context:\n{context_to_use}\n\nQuestion: {q}\n\nAnswer concisely and cite sources."
            llm_resp = call_openrouter([{"role": "system", "content": system}, {"role": "user", "content": user}])
            if "INSUFFICIENT_CONTEXT" in (llm_resp or "").upper():
                # fallback LLM-only
                fallback = call_openrouter([{"role": "user", "content": q}])
                answer = f"⚠️ Uploaded documents don't cover this. From OpenRouter:\n\n{fallback}"
                used_from_openrouter = True
            else:
                answer = llm_resp.strip()
                if not answer.lower().startswith(("assistant:", "answer:")):
                    answer = "Assistant: " + answer
                # prepare sources from top context
                sample_sources = chosen_file_chunks if chosen_file_chunks else top_for_context
                for m in sample_sources[:10]:
                    meta = m.get("metadata") or {}
                    enhanced_sources.append({
                        "id": m.get("id"),
                        "filename": meta.get("filename"),
                        "page": meta.get("page"),
                        "preview": (m.get("content") or "")[:250],
                        "score": get_score_val(m),
                    })
        except Exception as e:
            log.exception("OpenRouter call failed: %s", e)
            # fallback to short extractive snippet
            snippet = (context_to_use or "")[:800]
            answer = f"Error contacting OpenRouter. Partial context:\n\n{snippet}"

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
        log.warning("Failed to save chat record: %s", e)

    resp = {"answer": answer, "sources": enhanced_sources}
    if DEBUG:
        resp["_debug"] = {"dominant_file": dominant_file, "top_k": TOP_K, "stats": stats if 'stats' in locals() else {}}
    return resp

# ---------- startup ----------
@app.on_event("startup")
def on_startup():
    try:
        ensure_indexes()
        log.info("MongoDB indexes ensured")
    except Exception as e:
        log.warning("ensure_indexes() failed: %s", e)
    try:
        _ensure_chroma()
        log.info("Chroma client/collection ready")
    except Exception as e:
        log.warning("Chroma init failed: %s", e)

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

