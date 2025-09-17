# src/database.py
"""
Lazy MongoDB helpers. Requires MONGO_URL in the environment.
Provides callable getters for collections to avoid import-time network calls.
"""
from __future__ import annotations
import os
import logging
from pathlib import Path
from typing import Optional, Dict, Any
import hashlib
from datetime import datetime

import certifi
from pymongo import MongoClient
from pymongo.errors import ServerSelectionTimeoutError, DuplicateKeyError
from pymongo import ASCENDING, DESCENDING, TEXT

log = logging.getLogger(__name__)

MONGO_URL = os.getenv("MONGO_URL")
if not MONGO_URL:
    raise RuntimeError(
        "MONGO_URL environment variable is required but not set."
    )

MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "rag-cluster")
DEFAULT_SERVER_SELECTION_TIMEOUT_MS = int(os.getenv("MONGO_SERVER_TIMEOUT_MS", "5000"))

_client: Optional[MongoClient] = None
_db: Optional[Any] = None
_collections: Optional[Dict[str, Any]] = None
_indexes_ensured = False


def get_client() -> MongoClient:
    global _client, _db
    if _client is not None:
        return _client

    try:
        _client = MongoClient(
            MONGO_URL,
            serverSelectionTimeoutMS=DEFAULT_SERVER_SELECTION_TIMEOUT_MS,
            tls=True,
            tlsCAFile=certifi.where(),
        )
        _client.admin.command("ping")
        log.info("Connected to MongoDB")
    except ServerSelectionTimeoutError as exc:
        log.exception("Failed to connect to MongoDB: %s", exc)
        raise

    _db = _client[MONGO_DB_NAME]
    return _client


def get_db():
    global _db
    if _db is None:
        get_client()
    return _db


def init_collections() -> Dict[str, Any]:
    """
    Initialize and cache collection objects and ensure indexes once.
    """
    global _collections, _indexes_ensured
    if _collections is not None:
        return _collections

    database = get_db()
    _collections = {
        "files": database["files"],
        "records": database["records"],
        "token_usage": database["token_usage"],
        "admin_settings": database["admin_settings"],
    }

    if not _indexes_ensured:
        try:
            _collections["files"].create_index([("file_hash", ASCENDING)], unique=True)
            _collections["files"].create_index([("status", ASCENDING)])

            _collections["records"].create_index([("file_id", ASCENDING)])
            _collections["records"].create_index(
                [("file_id", ASCENDING), ("department", ASCENDING), ("salary", DESCENDING)]
            )
            _collections["records"].create_index([("$**", TEXT)])

            _collections["token_usage"].create_index([("user_id", ASCENDING)])
            _collections["token_usage"].create_index([("timestamp", DESCENDING)])
            _collections["token_usage"].create_index([("user_id", ASCENDING), ("timestamp", DESCENDING)])
            _collections["token_usage"].create_index([("billing_period", ASCENDING)])

            _collections["admin_settings"].create_index([("setting_type", ASCENDING)], unique=True)

 

            log.info("MongoDB indexes ensured")
        except Exception as exc:
            log.exception("Error creating indexes: %s", exc)
        finally:
            _indexes_ensured = True

    return _collections


# Exported convenience getters (call these to obtain the real collection)
def files_collection():
    return init_collections()["files"]


def records_collection():
    return init_collections()["records"]


def token_usage_collection():
    return init_collections()["token_usage"]


def admin_settings_collection():
    return init_collections()["admin_settings"]


# Provide an explicit ensure_indexes wrapper (server calls this at startup)
def ensure_indexes():
    init_collections()


# Utilities
def compute_file_hash(path: str) -> str:
    import hashlib as _hashlib
    h = _hashlib.sha256()
    p = Path(path)
    try:
        st = p.stat()
        h.update(str(st.st_size).encode())
        h.update(str(int(st.st_mtime)).encode())
    except Exception:
        h.update(str(path).encode())
    return h.hexdigest()


def save_file_record(document_id: str, file_name: str, ext: str, chunks: int, path: str) -> None:
    payload = {
        "document_id": document_id,
        "file_hash": compute_file_hash(path),
        "file_name": file_name,
        "ext": ext,
        "chunks": chunks,
        "path": path,
        "created_at": datetime.utcnow(),
        "status": "indexed",
    }
    try:
        files_collection().insert_one(payload)
    except DuplicateKeyError:
        log.info("File already indexed: %s", file_name)
    except Exception:
        log.exception("Failed to insert file record for %s", file_name)


def save_query_record(query: str, results: list) -> None:
    try:
        records_collection().insert_one({
            "query": query,
            "results": results,
            "created_at": datetime.utcnow()
        })
    except Exception:
        log.exception("Failed to save query record for query: %s", query)



# import os
# from pymongo import MongoClient, ASCENDING, DESCENDING, TEXT
# from dotenv import load_dotenv

# load_dotenv()

# # MongoDB URL from .env
# # MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
# # -------- MongoDB setup (small hardening) --------
# MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")

# # add a short serverSelectionTimeoutMS so dev fails faster if Mongo isn't up
# client = MongoClient(MONGO_URL, serverSelectionTimeoutMS=5000)

# # quick ping so connection issues surface at import time (non-fatal)
# try:
#     client.admin.command("ping")
# except Exception as e:
#     print(f"[WARN] Cannot contact MongoDB at {MONGO_URL}: {e}")

# # Database + collections
# db = client["dynamic_query_db"]
# files_collection = db["files"]
# records_collection = db["records"]
# token_usage_collection = db["token_usage"]
# admin_settings_collection = db["admin_settings"]




# # Collections
# files_collection = db["files"]                 
# records_collection = db["records"]             
# token_usage_collection = db["token_usage"]     
# admin_settings_collection = db["admin_settings"]  

# # Ensure indexes
# def ensure_indexes():
#     # files
#     files_collection.create_index([("status", ASCENDING)])
#     files_collection.create_index([("file_hash", ASCENDING)], unique=True)

#     # records
#     records_collection.create_index([("file_id", ASCENDING)])
#     records_collection.create_index([("file_id", ASCENDING), ("department", ASCENDING), ("salary", DESCENDING)])
#     records_collection.create_index([("$**", TEXT)])  

#     # token usage
#     token_usage_collection.create_index([("user_id", ASCENDING)])
#     token_usage_collection.create_index([("timestamp", DESCENDING)])
#     token_usage_collection.create_index([("user_id", ASCENDING), ("timestamp", DESCENDING)])
#     token_usage_collection.create_index([("billing_period", ASCENDING)])

#     # admin settings
#     admin_settings_collection.create_index([("setting_type", ASCENDING)], unique=True)
