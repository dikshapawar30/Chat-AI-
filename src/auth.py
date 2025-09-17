import os
import time
import json
from typing import Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr
from jose import jwt, JWTError
from passlib.context import CryptContext
from authlib.integrations.starlette_client import OAuth

from src.database import users_collection


router = APIRouter(prefix="/auth", tags=["auth"])

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
JWT_ALG = os.getenv("JWT_ALG", "HS256")
JWT_EXPIRES_SECONDS = int(os.getenv("JWT_EXPIRES_SECONDS", "86400"))

FRONTEND_REDIRECT_URL = os.getenv("FRONTEND_AUTH_REDIRECT", "http://localhost:3000/")


class SignupIn(BaseModel):
    email: EmailStr
    password: str
    name: Optional[str] = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return pwd_context.verify(password, password_hash)
    except Exception:
        return False


def issue_jwt(user: Dict[str, Any]) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user.get("_id", user.get("id", user.get("provider_sub", "unknown")))),
        "email": user.get("email"),
        "name": user.get("name"),
        "iat": now,
        "exp": now + JWT_EXPIRES_SECONDS,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)


def decode_jwt(token: str) -> Dict[str, Any]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
    except JWTError as exc:
        raise HTTPException(status_code=401, detail=f"Invalid token: {exc}")


@router.post("/signup")
def signup(body: SignupIn):
    users = users_collection()
    existing = users.find_one({"email": body.email})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    doc = {
        "email": body.email,
        "name": body.name or body.email.split("@")[0],
        "password_hash": hash_password(body.password),
        "provider": "local",
        "created_at": int(time.time()),
    }
    users.insert_one(doc)
    token = issue_jwt(doc)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/login")
def login(body: LoginIn):
    users = users_collection()
    user = users.find_one({"email": body.email})
    if not user or not verify_password(body.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = issue_jwt(user)
    return {"access_token": token, "token_type": "bearer"}


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


def get_current_user(request: Request) -> Dict[str, Any]:
    auth = request.headers.get("authorization") or request.headers.get("Authorization")
    if not auth or not auth.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = auth.split(" ", 1)[1].strip()
    payload = decode_jwt(token)
    return payload


@router.get("/me")
def me(user: Dict[str, Any] = Depends(get_current_user)):
    return {"user": user}


# -------- OAuth (Google + Microsoft) --------
oauth = OAuth()

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")

MS_CLIENT_ID = os.getenv("MS_CLIENT_ID") or os.getenv("AZURE_AD_CLIENT_ID")
MS_CLIENT_SECRET = os.getenv("MS_CLIENT_SECRET") or os.getenv("AZURE_AD_CLIENT_SECRET")
MS_TENANT_ID = os.getenv("MS_TENANT_ID", "common")

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")

if GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET:
    oauth.register(
        name="google",
        client_id=GOOGLE_CLIENT_ID,
        client_secret=GOOGLE_CLIENT_SECRET,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )

if MS_CLIENT_ID and MS_CLIENT_SECRET:
    oauth.register(
        name="microsoft",
        client_id=MS_CLIENT_ID,
        client_secret=MS_CLIENT_SECRET,
        server_metadata_url=f"https://login.microsoftonline.com/{MS_TENANT_ID}/v2.0/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile User.Read"},
    )


def _oauth_finish_and_redirect(profile: Dict[str, Any]) -> RedirectResponse:
    users = users_collection()
    provider = profile.get("provider")
    sub = profile.get("sub") or profile.get("id")
    email = profile.get("email") or (profile.get("emails", [{}])[0].get("value") if isinstance(profile.get("emails"), list) else None)
    name = profile.get("name") or profile.get("displayName") or (profile.get("given_name", "") + " " + profile.get("family_name", "")).strip()

    q = {"provider": provider, "provider_sub": sub}
    update = {
        "$set": {
            "provider": provider,
            "provider_sub": sub,
            "email": email,
            "name": name or email,
            "last_login": int(time.time()),
        }
    }
    users.update_one(q, update, upsert=True)
    user = users.find_one(q)
    token = issue_jwt(user)

    redirect_url = f"{FRONTEND_REDIRECT_URL}?token={token}"
    return RedirectResponse(redirect_url, status_code=302)


@router.get("/google/login")
async def google_login(request: Request):
    if "google" not in oauth:
        raise HTTPException(status_code=400, detail="Google OAuth not configured")
    redirect_uri = f"{API_BASE_URL}/auth/google/callback"
    return await oauth.google.authorize_redirect(request, redirect_uri)


@router.get("/google/callback")
async def google_callback(request: Request):
    token = await oauth.google.authorize_access_token(request)
    userinfo = token.get("userinfo")
    if not userinfo:
        # Fallback to fetch userinfo endpoint
        userinfo = await oauth.google.parse_id_token(request, token)
    profile = dict(userinfo)
    profile["provider"] = "google"
    return _oauth_finish_and_redirect(profile)


@router.get("/microsoft/login")
async def ms_login(request: Request):
    if "microsoft" not in oauth:
        raise HTTPException(status_code=400, detail="Microsoft OAuth not configured")
    redirect_uri = f"{API_BASE_URL}/auth/microsoft/callback"
    return await oauth.microsoft.authorize_redirect(request, redirect_uri)


@router.get("/microsoft/callback")
async def ms_callback(request: Request):
    token = await oauth.microsoft.authorize_access_token(request)
    id_token = token.get("id_token")
    claims = {}
    if id_token:
        try:
            # Do not verify signature here; Authlib already did. We just decode.
            claims = jwt.get_unverified_claims(id_token)  # type: ignore
        except Exception:
            claims = {}
    # Best-effort user info
    profile = {
        "sub": claims.get("sub") or claims.get("oid"),
        "email": claims.get("email") or claims.get("preferred_username"),
        "name": claims.get("name"),
        "provider": "microsoft",
    }
    return _oauth_finish_and_redirect(profile)


