import requests, json, os, time, re
from datetime import datetime
from typing import List, Dict, Any, Optional

from src.database import records_collection
from src.query_engine_utils import get_active_file, convert_objectid, NoActiveFileError

MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY")
MODEL_NAME = os.getenv("MISTRAL_MODEL", "mistral-small-latest")
MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"

# ... baki tumhara pura code same (clean_mistral_pipeline, generate_pipeline_mistral, fallback_pipeline, query_file_mongo)
