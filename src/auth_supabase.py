# src/auth_supabase.py
import os
from fastapi import Depends, HTTPException, Request
from jwt import PyJWKClient, decode
from typing import Dict

SUPABASE_URL = os.getenv("SUPABASE_URL") or os.getenv("NEXT_PUBLIC_SUPABASE_URL")  # set in backend env
if not SUPABASE_URL:
    raise RuntimeError("Set SUPABASE_URL in backend env (https://<proj>.supabase.co)")

JWKS_URL = f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json"
_jwk_client = PyJWKClient(JWKS_URL)

def verify_supabase_token(token: str) -> Dict:
    signing_key = _jwk_client.get_signing_key_from_jwt(token)
    # audience for anon tokens usually "authenticated" — test if necessary
    payload = decode(token, signing_key.key, algorithms=["RS256"], audience="authenticated")
    return payload

def supabase_auth_dependency(request: Request):
    auth = request.headers.get("Authorization")
    if not auth or not auth.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing token")
    token = auth.split(" ", 1)[1].strip()
    try:
        user = verify_supabase_token(token)
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Invalid token: {e}")
    return user
