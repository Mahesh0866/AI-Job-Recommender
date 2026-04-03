from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Request, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
import pickle
import pandas as pd
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity
import os
import json
import urllib.parse
from datetime import datetime, timedelta

# Password hashing
from passlib.context import CryptContext
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Google OAuth + JWT
from authlib.integrations.starlette_client import OAuth
from jose import jwt
from starlette.middleware.sessions import SessionMiddleware
from bson import ObjectId
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import HTMLResponse

from backend.resume_parser import parse_resume, extract_skills
from backend.resume_matcher import match_jobs

app = FastAPI()

# Make sure uploads directory exists
os.makedirs("uploads/profile_photos", exist_ok=True)
app.mount("/static", StaticFiles(directory="uploads"), name="static")

# ── User Profile Storage ─────────────────────────────────────────────────────
from pymongo import MongoClient
from dotenv import load_dotenv
import os
import json
import sqlite3

load_dotenv()

# ── JWT settings ─────────────────────────────────────────────────────────────
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-change-me")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRES_MINUTES = int(os.getenv("JWT_EXPIRES_MINUTES", "10080"))  # 7 days default
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://127.0.0.1:8501")
ADMIN_EMAILS = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}

def _create_access_token(*, user_id: str, email: str) -> str:
    now = datetime.utcnow()
    payload = {
        "sub": user_id,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=JWT_EXPIRES_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

def _public_user_doc(doc: dict) -> dict:
    """Return user doc safe for frontend (no password hash)."""
    if not doc:
        return {}
    out = dict(doc)
    if "_id" in out:
        out["_id"] = str(out["_id"])
    out.pop("hashed_password", None)
    out.pop("password", None)  # legacy field
    return out

_bearer = HTTPBearer(auto_error=False)

def _decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token.")

def get_current_user_doc(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    if not creds or not creds.credentials:
        raise HTTPException(status_code=401, detail="Missing bearer token.")
    payload = _decode_token(creds.credentials)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token subject.")
    user = None
    if users_collection is not None:
        try:
            user = users_collection.find_one({"_id": ObjectId(user_id)})
        except Exception:
            # Token sub might be non-ObjectId (e.g., email) in fallback mode
            user = users_collection.find_one({"email": user_id}) if isinstance(user_id, str) else None
    else:
        # SQLite fallback: token sub is stored as the sqlite user_id (we use email)
        user = _sqlite_find(str(user_id))
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")
    return user

def require_admin(user: dict = Depends(get_current_user_doc)) -> dict:
    email = (user.get("email") or "").strip().lower()
    if ADMIN_EMAILS and email not in ADMIN_EMAILS:
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user

# ── SQLite persistent fallback (used when MongoDB is unavailable) ────────────
# Stored at: backend/users.db  — survives server restarts
_SQLITE_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "users.db")

def _sqlite_init():
    conn = sqlite3.connect(_SQLITE_DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            data TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()
    print(f"[DB] SQLite initialised at: {_SQLITE_DB_PATH}")

def _sqlite_find(user_id: str):
    """Return parsed dict for user_id, or None."""
    try:
        conn = sqlite3.connect(_SQLITE_DB_PATH)
        row = conn.execute("SELECT data FROM users WHERE id=?", (user_id,)).fetchone()
        conn.close()
        if row:
            return json.loads(row[0])
    except Exception as e:
        print(f"[DB] SQLite read error: {e}")
    return None

def _sqlite_upsert(user_id: str, data: dict):
    """Merge data into existing record and persist (equivalent to MongoDB $set + upsert)."""
    try:
        existing = _sqlite_find(user_id) or {"_id": user_id}
        existing.update(data)
        existing["_id"] = user_id
        conn = sqlite3.connect(_SQLITE_DB_PATH)
        conn.execute(
            "INSERT OR REPLACE INTO users (id, data) VALUES (?, ?)",
            (user_id, json.dumps(existing, default=str))
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[DB] SQLite write error: {e}")

# Initialise SQLite on startup
_sqlite_init()

# ── MongoDB (primary) — falls back to SQLite if unavailable ─────────────────
users_collection = None
try:
    MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
    mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
    db_mongo = mongo_client["ai_job_recommender"]
    users_collection = db_mongo["users"]
    mongo_client.admin.command("ping")   # confirm live connection
    print("[DB] Connected to MongoDB ✅")
    # Seed default admin in MongoDB if missing
    if not users_collection.find_one({"_id": "admin@123"}):
        users_collection.insert_one({
            "_id": "admin@123", "password": "12345678",
            "searches": [], "viewed": [], "saved": [],
            "saved_jobs_data": {}, "resume_data": None
        })
except Exception as e:
    print(f"[DB] MongoDB unavailable — using SQLite fallback: {e}")
    users_collection = None
    # Seed default admin into SQLite if not there yet
    if not _sqlite_find("admin@123"):
        _sqlite_upsert("admin@123", {
            "password": "12345678",
            "searches": [], "viewed": [], "saved": [],
            "saved_jobs_data": {}, "resume_data": None,
            "auth_provider": "local"
        })
        print("[DB] Default admin seeded into SQLite.")

def get_user_profile(user_id):
    """Fetch user profile from MongoDB or SQLite fallback."""
    if users_collection is not None:
        profile = users_collection.find_one({"_id": user_id})
        if profile:
            return profile
    else:
        profile = _sqlite_find(user_id)
        if profile:
            return profile
    # Return empty template if not found
    return {"_id": user_id, "searches": [], "viewed": [], "saved": [], "saved_jobs_data": {}, "resume_data": None}

def update_user_profile(user_id, update_data):
    """Persist user profile changes to MongoDB or SQLite fallback."""
    if users_collection is not None:
        users_collection.update_one({"_id": user_id}, {"$set": update_data}, upsert=True)
    else:
        _sqlite_upsert(user_id, update_data)


# ── CORS Middleware ──────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Session middleware (required by authlib for OAuth state) ─────────────────
app.add_middleware(SessionMiddleware, secret_key=os.getenv("JWT_SECRET_KEY", "super-secret-jwt-key-change-me"))

# ── Google OAuth Setup ──────────────────────────────────────────────────────
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")

oauth = OAuth()
oauth.register(
    name="google",
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)

def verify_jwt_token(token: str) -> dict:
    """Legacy verifier used by older frontend paths."""
    return _decode_token(token)

@app.get("/auth/google/login")
async def google_login(request: Request):
    """Redirects the user to Google's OAuth consent screen."""
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="Google OAuth is not configured. Please set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env")
    redirect_uri = str(request.url_for("google_callback"))
    return await oauth.google.authorize_redirect(request, redirect_uri)

@app.get("/auth/google/callback")
async def google_callback(request: Request):
    """Handles the OAuth callback from Google."""
    try:
        token = await oauth.google.authorize_access_token(request)
    except Exception as e:
        print(f"[GOOGLE OAUTH ERROR] {e}")
        raise HTTPException(status_code=400, detail=f"Google OAuth error: {e}")
        
    user_info = token.get("userinfo")
    if not user_info:
        raise HTTPException(status_code=400, detail="Could not get user info from Google.")
    
    email = (user_info.get("email") or "").strip().lower()
    name = (user_info.get("name") or "").strip()
    picture = (user_info.get("picture") or "").strip()
    google_id = (user_info.get("sub") or "").strip()
    print(f"[GOOGLE OAUTH] User: {email}, Name: {name}")

    # Allow Google login even if MongoDB is down (SQLite fallback)
    use_sqlite = users_collection is None
    if not email:
        raise HTTPException(status_code=400, detail="Google account did not return an email.")

    if use_sqlite:
        existing = _sqlite_find(email)
        if not existing:
            doc = {
                "_id": email,
                "name": name,
                "email": email,
                "phone": "",
                "gender": "",
                "address": "",
                "linkedin": "",
                "github": "",
                "photo_url": picture,
                "avatar_type": "male",
                "provider": "google",
                "google_id": google_id,
                "created_at": datetime.utcnow().isoformat(),
                "searches": [],
                "viewed": [],
                "saved": [],
                "saved_jobs_data": {},
                "resume_data": None,
            }
            _sqlite_upsert(email, doc)
            user = _sqlite_find(email)
        else:
            patch = {}
            if picture and not existing.get("photo_url"):
                patch["photo_url"] = picture
            if name and not existing.get("name"):
                patch["name"] = name
            if google_id and not existing.get("google_id"):
                patch["google_id"] = google_id
            if patch:
                _sqlite_upsert(email, patch)
                user = _sqlite_find(email)
            else:
                user = existing
        jwt_token = _create_access_token(user_id=email, email=email)
    else:
        existing = users_collection.find_one({"email": email})
        if not existing:
            doc = {
                "name": name,
                "email": email,
                "phone": "",
                "gender": "",
                "address": "",
                "linkedin": "",
                "github": "",
                "photo_url": picture,
                "avatar_type": "male",
                "provider": "google",
                "google_id": google_id,
                "created_at": datetime.utcnow().isoformat(),
                "searches": [],
                "viewed": [],
                "saved": [],
                "saved_jobs_data": {},
                "resume_data": None,
            }
            ins = users_collection.insert_one(doc)
            user_id = str(ins.inserted_id)
            user = users_collection.find_one({"_id": ObjectId(user_id)})
        else:
            user_id = str(existing["_id"])
            patch = {}
            if picture and not existing.get("photo_url"):
                patch["photo_url"] = picture
            if name and not existing.get("name"):
                patch["name"] = name
            if google_id and not existing.get("google_id"):
                patch["google_id"] = google_id
            if patch:
                users_collection.update_one({"_id": existing["_id"]}, {"$set": patch})
                user = users_collection.find_one({"_id": existing["_id"]})
            else:
                user = existing
        jwt_token = _create_access_token(user_id=user_id, email=email)

    # Redirect back to Streamlit with the token (frontend will store token)
    streamlit_url = f"{FRONTEND_URL}/?token={urllib.parse.quote(jwt_token)}"
    return RedirectResponse(url=streamlit_url)

@app.get("/me")
def me(user: dict = Depends(get_current_user_doc)):
    """Return current logged-in user (JWT bearer)."""
    return {"user": _public_user_doc(user)}

@app.post("/me/photo")
async def upload_profile_photo(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user_doc),
):
    """Upload and persist profile photo. Saves /uploads/profile_photos/{user_id}.jpg"""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file.")

    user_id = str(user["_id"])
    out_dir = os.path.join("uploads", "profile_photos")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{user_id}.jpg")

    with open(out_path, "wb") as f:
        f.write(content)

    # Update MongoDB photo_url to static path
    photo_url = f"/static/profile_photos/{user_id}.jpg"
    users_collection.update_one({"_id": user["_id"]}, {"$set": {"photo_url": photo_url}})

    return {"photo_url": photo_url}

# Backward-compatible older endpoint (kept so existing frontend doesn't break)
@app.get("/auth/me")
def auth_me(token: str):
    payload = verify_jwt_token(token)
    return payload

# Global variables to store models and data
data = {}

def load_data():
    """Loads model files from disk."""
    global data
    try:
        # Get absolute path to the directory where this script is located
        current_dir = os.path.dirname(os.path.abspath(__file__))
        
        # Helper to load pickle
        def load_pkl(filename):
            with open(os.path.join(current_dir, filename), 'rb') as f:
                return pickle.load(f)

        print("Loading models...")
        data['df'] = load_pkl('df.pkl')
        data['tfidf'] = load_pkl('tfidf.pkl')
        data['tfidf_matrix'] = load_pkl('tfidf_matrix.pkl')
        # indices.pkl might be a series mapping title to index, useful if input is a job title
        # For this simple "real time search", we assume input is text queries (skills/titles)
        # so we might not strictly need indices.pkl if we just transform the query.
        # But let's load it just in case.
        if os.path.exists(os.path.join(current_dir, 'indices.pkl')):
             data['indices'] = load_pkl('indices.pkl')
        
        print("Models loaded successfully!")
    except FileNotFoundError as e:
        # Allow API to start without local model files.
        # Endpoints that depend on these will return empty results/500 as appropriate.
        print(f"WARNING: Missing model file(s): {e}. Local recommendations/analytics disabled.")
        data['df'] = None
        data['tfidf'] = None
        data['tfidf_matrix'] = None
        data['indices'] = None
    except Exception as e:
        print(f"Error loading models: {e}")
        raise RuntimeError("Failed to load models")

# Load data on startup
load_data()

class SearchRequest(BaseModel):
    query: str
    top_k: int = 20 # Increased default limit significantly

class UserActionRequest(BaseModel):
    user_id: str = "default"
    action: str  # "search", "view", or "save"
    item: str    # The query string, or the job title
    job_data: dict = None

@app.get("/")
def home():
    return {"message": "Job Recommendation API is Running"}

@app.post("/user/action")
def track_user_action(req: UserActionRequest):
    """Tracks a user search query, viewed job, or saved job to build their profile."""
    uid = req.user_id
    profile = get_user_profile(uid)
    
    if "saved_jobs_data" not in profile:
        profile["saved_jobs_data"] = {}
    
    if req.action == "search":
        if req.item not in profile.get("searches", []):
            searches = profile.get("searches", [])
            searches.append(req.item)
            profile["searches"] = searches[-20:]
    elif req.action == "view":
        if req.item not in profile.get("viewed", []):
            viewed = profile.get("viewed", [])
            viewed.append(req.item)
            profile["viewed"] = viewed[-30:]
    elif req.action == "save":
        if req.item not in profile.get("saved", []):
            saved = profile.get("saved", [])
            saved.append(req.item)
            profile["saved"] = saved[-50:]
        if req.job_data:
            profile["saved_jobs_data"][req.item] = req.job_data
    elif req.action == "unsave":
        if req.item in profile.get("saved", []):
            profile["saved"].remove(req.item)
        if req.item in profile.get("saved_jobs_data", {}):
            del profile["saved_jobs_data"][req.item]
            
    update_user_profile(uid, profile)
    return {"status": "success", "action": req.action, "item": req.item}

class LoginRequest(BaseModel):
    user_id: str
    password: str
    gender: str | None = None

class RegisterRequest(BaseModel):
    user_id: str
    password: str
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    gender: str | None = None

# ── New Auth API (email + JWT) ───────────────────────────────────────────────
class AuthRegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    phone: str | None = None
    gender: str | None = None
    address: str | None = ""
    linkedin: str | None = ""
    github: str | None = ""
    photo_url: str | None = ""
    avatar_type: str | None = None  # male/female/other

class AuthLoginRequest(BaseModel):
    email: str
    password: str

@app.post("/auth/register")
def auth_register(req: AuthRegisterRequest):
    """
    Register user (email/password) in MongoDB with bcrypt hash and return JWT.
    """
    if users_collection is None:
        raise HTTPException(status_code=503, detail="MongoDB unavailable. Cannot register users.")

    name = (req.name or "").strip()
    email = (req.email or "").strip().lower()
    password = (req.password or "").strip()

    if not name:
        raise HTTPException(status_code=400, detail="Name is required.")
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email is required.")
    if not password or len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    if users_collection.find_one({"email": email}):
        raise HTTPException(status_code=409, detail="Email already registered. Please log in.")

    hashed_password = pwd_context.hash(password)
    gender = (req.gender or "").strip().lower() or ""
    avatar_type = (req.avatar_type or "").strip().lower() or (gender if gender in {"male", "female"} else "male")

    doc = {
        "name": name,
        "email": email,
        "hashed_password": hashed_password,
        "phone": (req.phone or "").strip(),
        "gender": gender,
        "address": (req.address or "").strip(),
        "linkedin": (req.linkedin or "").strip(),
        "github": (req.github or "").strip(),
        "photo_url": (req.photo_url or "").strip(),
        "avatar_type": avatar_type,
        "provider": "email",
        "created_at": datetime.utcnow().isoformat(),
        # App data
        "searches": [],
        "viewed": [],
        "saved": [],
        "saved_jobs_data": {},
        "resume_data": None,
    }

    inserted = users_collection.insert_one(doc)
    user_id = str(inserted.inserted_id)
    token = _create_access_token(user_id=user_id, email=email)

    saved = users_collection.find_one({"_id": ObjectId(user_id)})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _public_user_doc(saved),
    }

@app.post("/auth/login")
def auth_login(req: AuthLoginRequest):
    """
    Login user (email/password) from MongoDB and return JWT + full profile.
    """
    if users_collection is None:
        raise HTTPException(status_code=503, detail="MongoDB unavailable. Cannot login users.")

    email = (req.email or "").strip().lower()
    password = (req.password or "").strip()

    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email is required.")
    if not password:
        raise HTTPException(status_code=400, detail="Password is required.")

    user = users_collection.find_one({"email": email})
    if not user:
        raise HTTPException(status_code=404, detail="User not found. Please register first.")

    hashed = user.get("hashed_password") or ""
    if not hashed or not pwd_context.verify(password, hashed):
        raise HTTPException(status_code=401, detail="Incorrect password.")

    user_id = str(user["_id"])
    token = _create_access_token(user_id=user_id, email=email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _public_user_doc(user),
    }

@app.get("/admin/users")
def admin_users(_: dict = Depends(require_admin)):
    """Admin: list all users (MongoDB)."""
    if users_collection is None:
        raise HTTPException(status_code=503, detail="MongoDB unavailable.")
    users = []
    for u in users_collection.find({}, {
        "_id": 1, "name": 1, "email": 1, "phone": 1, "gender": 1,
        "provider": 1, "photo_url": 1, "created_at": 1
    }):
        u["_id"] = str(u["_id"])
        users.append(u)
    return {"users": users}

@app.get("/admin", response_class=HTMLResponse)
def admin_page():
    """Simple admin dashboard (token-protected via JS fetch)."""
    return """
<!doctype html>
<html>
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Admin Dashboard</title>
  <style>
    body{font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial;margin:24px;background:#0b1220;color:#e6e6e6}
    .card{max-width:1100px;margin:0 auto;background:#111a2e;border:1px solid rgba(255,255,255,.08);border-radius:14px;padding:18px}
    h1{margin:0 0 12px 0;font-size:20px}
    .row{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px}
    input{flex:1;min-width:260px;padding:10px 12px;border-radius:10px;border:1px solid rgba(255,255,255,.14);background:#0b1220;color:#fff}
    button{padding:10px 14px;border-radius:10px;border:0;background:#fff;color:#111;font-weight:700;cursor:pointer}
    table{width:100%;border-collapse:collapse;margin-top:14px}
    th,td{padding:10px;border-bottom:1px solid rgba(255,255,255,.08);text-align:left;font-size:13px}
    th{font-size:11px;color:rgba(255,255,255,.65);text-transform:uppercase;letter-spacing:.5px}
    img{width:34px;height:34px;border-radius:50%;object-fit:cover;border:1px solid rgba(255,255,255,.2)}
    .muted{color:rgba(255,255,255,.65);font-size:12px}
  </style>
</head>
<body>
  <div class="card">
    <h1>Admin Dashboard</h1>
    <div class="muted">Paste an admin JWT (Bearer token) then Load Users.</div>
    <div class="row">
      <input id="token" placeholder="JWT token (access_token)"/>
      <button id="load">Load Users</button>
    </div>
    <div id="err" class="muted"></div>
    <table>
      <thead>
        <tr>
          <th>Name</th><th>Email</th><th>Phone</th><th>Gender</th>
          <th>Login Method</th><th>Photo</th><th>Registered Date</th>
        </tr>
      </thead>
      <tbody id="tbody"></tbody>
    </table>
  </div>
<script>
const $ = (id)=>document.getElementById(id);
function esc(s){return String(s??'').replace(/[&<>"']/g,m=>({ "&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;" }[m]));}
function photoCell(u){
  const url = u.photo_url ? u.photo_url : "";
  if(!url) return "";
  return `<img src="${esc(url)}" alt="photo"/>`;
}
$("load").onclick = async ()=>{
  $("err").textContent = "";
  $("tbody").innerHTML = "";
  const token = $("token").value.trim();
  if(!token){ $("err").textContent = "Token required."; return; }
  try{
    const r = await fetch("/admin/users", { headers: { "Authorization": "Bearer " + token }});
    const j = await r.json();
    if(!r.ok){ $("err").textContent = j.detail || "Request failed."; return; }
    for(const u of j.users){
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${esc(u.name)}</td>
        <td>${esc(u.email)}</td>
        <td>${esc(u.phone)}</td>
        <td>${esc(u.gender)}</td>
        <td>${esc(u.provider)}</td>
        <td>${photoCell(u)}</td>
        <td>${esc(u.created_at)}</td>
      `;
      $("tbody").appendChild(tr);
    }
  }catch(e){
    $("err").textContent = e?.message || String(e);
  }
};
</script>
</body>
</html>
"""

@app.post("/user/login")
def login_user(req: LoginRequest):
    """Logs in an existing user."""
    uid = req.user_id.strip()
    pwd = req.password.strip()
    print(f"[LOGIN] Attempt for user: {uid}")
    
    if not uid or not pwd:
        raise HTTPException(status_code=400, detail="User ID and password are required.")
        
    db_user = get_user_profile(uid)
    # Treat the empty template (user not in DB) as "not found"
    if not db_user or (not db_user.get("password") and not db_user.get("auth_provider")):
        db_user = None
        
    if not db_user:
        print(f"[LOGIN] User not found: {uid}")
        raise HTTPException(status_code=404, detail="User not found. Please register first.")
        
    stored_password = db_user.get("password", "")
    
    # Support both hashed and legacy plain-text passwords
    if stored_password.startswith("$2b$") or stored_password.startswith("$2a$"):
        # Password is hashed — verify with bcrypt
        if not pwd_context.verify(pwd, stored_password):
            print(f"[LOGIN] Incorrect password (hashed) for: {uid}")
            raise HTTPException(status_code=401, detail="Incorrect password.")
        print(f"[LOGIN] Hashed password verified for: {uid}")
    elif stored_password:
        # Legacy plain-text password — verify then upgrade to hashed
        if stored_password != pwd:
            print(f"[LOGIN] Incorrect password (plain) for: {uid}")
            raise HTTPException(status_code=401, detail="Incorrect password.")
        # Upgrade to hashed password
        hashed = pwd_context.hash(pwd)
        update_user_profile(uid, {"password": hashed})
        print(f"[LOGIN] Upgraded plain-text password to hashed for: {uid}")
         
    # Extract profile data
    gender = ""
    custom_photo = ""
    name = ""
    phone = ""
    personal_info = {}
    if db_user.get("resume_data") and db_user["resume_data"].get("personal_info"):
        personal_info = db_user["resume_data"]["personal_info"]
        gender = personal_info.get("gender", "").lower()
        custom_photo = personal_info.get("custom_photo", "")
        name = personal_info.get("name", "")
        phone = personal_info.get("phone", "")
    
    print(f"[LOGIN] Success for: {uid}")
    return {
        "status": "success", 
        "message": "Logged in successfully", 
        "user_id": uid, 
        "gender": gender,
        "custom_photo": custom_photo,
        "name": name,
        "phone": phone
    }

@app.post("/user/register")
def register_user(req: RegisterRequest):
    """Registers a new user with full profile information."""
    uid = req.user_id.strip()
    pwd = req.password.strip()
    print(f"[REGISTER] Attempt for user: {uid}")
    print(f"[REGISTER] Data received — name: {req.name}, email: {req.email}, phone: {req.phone}, gender: {req.gender}")
    
    if not uid or not pwd:
        raise HTTPException(status_code=400, detail="User ID and password are required.")
    
    if len(pwd) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
        
    # Check if user already exists
    existing = None
    if users_collection is not None:
        existing = users_collection.find_one({"_id": uid})
    else:
        existing = _sqlite_find(uid)
    db_user = existing
        
    if db_user:
        print(f"[REGISTER] User already exists: {uid}")
        raise HTTPException(status_code=400, detail="User already exists. Please log in.")
    
    # Hash the password — NEVER store plain text
    hashed_password = pwd_context.hash(pwd)
    print(f"[REGISTER] Password hashed successfully for: {uid}")
    
    # Build personal info from registration data
    personal_info = {}
    if req.name:
        personal_info["name"] = req.name.strip()
    if req.email:
        personal_info["email"] = req.email.strip()
    if req.phone:
        personal_info["phone"] = req.phone.strip()
    if req.gender:
        personal_info["gender"] = req.gender.strip()
    
    new_profile = {
        "password": hashed_password,
        "searches": [],
        "viewed": [],
        "saved": [],
        "saved_jobs_data": {},
        "resume_data": {"personal_info": personal_info} if personal_info else None,
        "auth_provider": "local",
        "created_at": datetime.utcnow().isoformat()
    }
        
    update_user_profile(uid, new_profile)
    print(f"[REGISTER] User saved to database: {uid}")
    
    # Verify the user was actually saved
    if users_collection is not None:
        verify_user = users_collection.find_one({"_id": uid})
    else:
        verify_user = _sqlite_find(uid)
    
    if verify_user:
        print(f"[REGISTER] ✅ Verified: user {uid} exists in database")
    else:
        print(f"[REGISTER] ❌ WARNING: user {uid} NOT found after save!")
    
    return {
        "status": "success", 
        "message": "Registered successfully. You are now logged in.", 
        "user_id": uid, 
        "gender": req.gender or "",
        "name": req.name or ""
    }

@app.get("/user/recommendations")
def get_personalized_recommendations(user_id: str = "default", top_k: int = 15):
    """Generates personalized job recommendations based on tracked user behavior."""
    profile = get_user_profile(user_id)
    if not profile.get("searches") and not profile.get("viewed") and not profile.get("saved"):
        return {"results": []}
    
    # 1. Build a 'preference profile' text document from user's history
    # Weighted by appending important items more times, or simply joining them together
    pref_text_parts = []
    
    # Add searches (weight 1x)
    pref_text_parts.extend(profile.get("searches", []))
    
    # Add viewed jobs (weight 2x)
    for view in profile.get("viewed", []):
        pref_text_parts.extend([view, view]) 
        
    # Add saved jobs (weight 3x)
    for save in profile.get("saved", []):
        pref_text_parts.extend([save, save, save])
        
    if not pref_text_parts:
        return {"results": []} # No history to base recommendations on
        
    combined_preference_query = " ".join(pref_text_parts)
    
    # 2. Recommend based on this combined text using TF-IDF
    local_results = []
    try:
        tfidf = data.get('tfidf')
        tfidf_matrix = data.get('tfidf_matrix')
        df = data.get('df')

        if tfidf is not None and tfidf_matrix is not None and df is not None:
            query_vec = tfidf.transform([combined_preference_query])
            cosine_sim = cosine_similarity(query_vec, tfidf_matrix).flatten()
            
            # Get top indices
            # Exclude jobs already saved/viewed if desired, but we'll keep it simple for now
            top_indices = cosine_sim.argsort()[-top_k:][::-1]
            
            for idx in top_indices:
                if cosine_sim[idx] > 0.05: # Slight threshold
                    item = df.iloc[idx].to_dict()
                    item['similarity_score'] = float(cosine_sim[idx])
                    
                    if 'Job Title' in item: item['job'] = item.pop('Job Title')
                    if 'Company Name' in item: item['company_name'] = item.pop('Company Name')
                    if 'Location' in item: item['location'] = item.pop('Location')
                    if 'Job Description' in item: item['job_details'] = item.pop('Job Description')

                    for key, val in item.items():
                        if pd.isna(val): item[key] = None
                    
                    local_results.append(item)
    except Exception as e:
        print(f"Error generating personalized recs: {e}")
        
    return {"results": local_results[:top_k]}

@app.get("/user/saved_jobs")
def get_saved_jobs(user_id: str = "default"):
    """Fetches full job data for the jobs the user has saved."""
    profile = get_user_profile(user_id)
    saved_titles = profile.get("saved", [])
    if not saved_titles:
        return {"results": []}
        
    saved_jobs_data = profile.get("saved_jobs_data", {})
    df = data.get('df')
    has_df = df is not None and any(col in df.columns for col in ['job', 'Job Title'])
        
    saved_jobs = []
    # Reverse to show most recently saved jobs first
    for title in reversed(saved_titles):
        # 1. Try from saved_jobs_data
        if title in saved_jobs_data:
            job_item = dict(saved_jobs_data[title])
            if 'Job Title' in job_item: job_item['job'] = job_item.pop('Job Title')
            if 'Company Name' in job_item: job_item['company_name'] = job_item.pop('Company Name')
            if 'Location' in job_item: job_item['location'] = job_item.pop('Location')
            if 'Job Description' in job_item: job_item['job_details'] = job_item.pop('Job Description')
            saved_jobs.append(job_item)
            continue
            
        # 2. Fallback to lookup in local dataframe
        if has_df:
            match_col = 'Job Title' if 'Job Title' in df.columns else 'job' if 'job' in df.columns else None
            if match_col:
                matches = df[df[match_col] == title]
                if not matches.empty:
                    item = matches.iloc[0].to_dict()
                    if 'Job Title' in item: item['job'] = item.pop('Job Title')
                    if 'Company Name' in item: item['company_name'] = item.pop('Company Name')
                    if 'Location' in item: item['location'] = item.pop('Location')
                    if 'Job Description' in item: item['job_details'] = item.pop('Job Description')

                    for key, val in item.items():
                        if pd.isna(val): item[key] = None
                    
                    saved_jobs.append(item)
            
    return {"results": saved_jobs}

import httpx
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

ADZUNA_APP_ID = os.getenv("API_ID")
ADZUNA_APP_KEY = os.getenv("ADZUNA_API_KEY")

async def fetch_adzuna_jobs(query: str, top_k: int = 10):
    """Fetches jobs from Adzuna API."""
    if not ADZUNA_APP_ID or not ADZUNA_APP_KEY:
        print("Adzuna API credentials missing.")
        return []
    
    url = "https://api.adzuna.com/v1/api/jobs/in/search/1"
    params = {
        "app_id": ADZUNA_APP_ID,
        "app_key": ADZUNA_APP_KEY,
        "what": query,
        "results_per_page": top_k,
        "content-type": "application/json",
    }
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            
            jobs = []
            for item in data.get('results', []):
                jobs.append({
                    "job": item.get('title'),
                    "company_name": item.get('company', {}).get('display_name'),
                    "location": item.get('location', {}).get('display_name'),
                    "job_details": item.get('description'),
                    "work_type": item.get('contract_time', 'Unknown'), # Full time / Part time
                    "similarity_score": 1.0, # External results are "exact matches" for the query
                    "url": item.get('redirect_url')
                })
            return jobs
    except Exception as e:
        print(f"Error fetching from Adzuna: {e}")
        return []

@app.post("/recommend")
async def recommend(request: SearchRequest):
    query = request.query
    if not query:
        raise HTTPException(status_code=400, detail="Query is empty")

    # 1. Fetch Local Recommendations
    local_results = []
    try:
        tfidf = data.get('tfidf')
        tfidf_matrix = data.get('tfidf_matrix')
        df = data.get('df')

        if tfidf is not None and tfidf_matrix is not None and df is not None:
            # Transform the user query
            query_vec = tfidf.transform([query])
            
            # Calculate cosine similarity
            cosine_sim = cosine_similarity(query_vec, tfidf_matrix).flatten()
            
            # Get top-k indices
            top_indices = cosine_sim.argsort()[-request.top_k:][::-1]
            
            for idx in top_indices:
                if cosine_sim[idx] > 0.0:
                    item = df.iloc[idx].to_dict()
                    item['similarity_score'] = float(cosine_sim[idx])
                    # Ensure keys match standard format
                    if 'Job Title' in item: item['job'] = item.pop('Job Title')
                    if 'Company Name' in item: item['company_name'] = item.pop('Company Name')
                    if 'Location' in item: item['location'] = item.pop('Location')
                    if 'Job Description' in item: item['job_details'] = item.pop('Job Description')

                    # Handle NaN
                    for key, val in item.items():
                        if pd.isna(val):
                            item[key] = None
                    
                    local_results.append(item)
    except Exception as e:
        print(f"Error in local recommendation: {e}")

    # 2. Fetch External Recommendations (Live Jobs)
    external_results = await fetch_adzuna_jobs(query, top_k=request.top_k)
    
    # 3. Merge Results (Interleave or Append)
    # Let's put external (live) jobs first as they are likely more relevant "real time"
    combined_results = external_results + local_results
    
    # Limit to top_k * 2 or just slice
    return {"results": combined_results[:request.top_k * 2]}

@app.get("/titles")
def get_titles():
    """Returns a list of unique job titles for autocomplete."""
    df = data.get('df')
    if df is not None and 'job' in df.columns:
        # Get unique titles, drop NaNs, convert to list
        titles = df['job'].dropna().unique().tolist()
        return {"titles": sorted(titles)}
    return {"titles": []}

# ── Resume Upload Endpoint ──────────────────────────────────────────────────

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

@app.post("/upload-resume")
async def upload_resume(file: UploadFile = File(...), user_id: str = Form("default")):
    """
    Upload a PDF or DOCX resume file.
    Returns extracted profile + top 10 matched jobs.
    """
    # Validate file type
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")

    ext = file.filename.lower().rsplit(".", 1)[-1] if "." in file.filename else ""
    if ext not in ("pdf", "docx", "doc"):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: .{ext}. Please upload a PDF or DOCX file.",
        )

    # Read file bytes
    file_bytes = await file.read()
    if len(file_bytes) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="File too large. Maximum size is 10 MB.")
    if len(file_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        # 1. Parse resume → structured profile
        profile = parse_resume(file_bytes, file.filename)

        # Save profile to MongoDB for future opportunities if user is logged in
        if user_id != "default":
            existing = get_user_profile(user_id)
            db_resume_data = existing.get("resume_data") or {}
            
            # Merge parsed resume data into existing resume_data
            for k, v in profile.items():
                db_resume_data[k] = v
                
            # 2. Match against jobs → top 10
            matched_jobs = match_jobs(profile, top_k=10)
            db_resume_data["matched_jobs"] = matched_jobs
            
            update_user_profile(user_id, {"resume_data": db_resume_data})
        else:
            # Match directly if no user
            matched_jobs = match_jobs(profile, top_k=10)

        return {
            "profile": profile,
            "matched_jobs": matched_jobs,
        }

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"Error processing resume: {e}")
        raise HTTPException(status_code=500, detail=f"Error processing resume: {str(e)}")

@app.get("/user/profile")
def get_profile(user_id: str = "default"):
    """Returns the user's stored profile data including resume information."""
    if user_id == "default":
        raise HTTPException(status_code=400, detail="Please login to view profile.")
    profile = get_user_profile(user_id)
    resume_data = profile.get("resume_data", None)
    return {
        "user_id": user_id,
        "resume_data": resume_data,
        "has_resume": resume_data is not None
    }

class ProfileUpdateRequest(BaseModel):
    user_id: str
    personal_info: dict | None = None
    resume_data: dict | None = None
    clear_resume: bool = False

@app.post("/user/profile/update")
def update_profile(req: ProfileUpdateRequest):
    """Updates the user's profile, including personal_info or clearing resume."""
    if req.user_id == "default":
        raise HTTPException(status_code=400, detail="Cannot update default profile.")
        
    profile = get_user_profile(req.user_id)
    if profile.get("resume_data") is None:
        profile["resume_data"] = {}
        
    if "personal_info" not in profile["resume_data"]:
        profile["resume_data"]["personal_info"] = {}
        
    # Update personal info if provided
    if req.personal_info:
        for k, v in req.personal_info.items():
            profile["resume_data"]["personal_info"][k] = v

    # Clear resume if requested
    if req.clear_resume:
        # We must preserve custom_photo and google_picture
        preserved_personal = {}
        if profile.get("resume_data") and "personal_info" in profile["resume_data"]:
            old_pi = profile["resume_data"]["personal_info"]
            for field in ["name", "email", "gender", "google_picture", "custom_photo"]:
                if field in old_pi:
                    preserved_personal[field] = old_pi[field]
                    
        profile["resume_data"] = {"personal_info": preserved_personal}
        
    update_user_profile(req.user_id, profile)
    return {"status": "success", "message": "Profile updated."}

@app.post("/user/upload-photo")
async def upload_profile_photo(file: UploadFile = File(...), user_id: str = Form("default")):
    """Upload a custom profile photo. Stores file on disk and path in the user profile."""
    if user_id == "default":
        raise HTTPException(status_code=400, detail="Please login first.")

    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided.")

    ext = file.filename.lower().rsplit(".", 1)[-1] if "." in file.filename else ""
    if ext not in ("jpg", "jpeg", "png", "webp"):
        raise HTTPException(status_code=400, detail="Only image files (JPG, PNG, WebP) are supported.")

    file_bytes = await file.read()
    # 2MB Limit as requested
    if len(file_bytes) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image too large. Max 2 MB.")

    file_name = f"{user_id}_{int(datetime.now().timestamp())}.{ext}" if ext else f"{user_id}_{int(datetime.now().timestamp())}.jpg"
    file_path = os.path.join("uploads", "profile_photos", file_name)
    
    with open(file_path, "wb") as f:
        f.write(file_bytes)

    photo_url = f"http://127.0.0.1:8000/static/profile_photos/{file_name}"

    profile = get_user_profile(user_id)
    if profile.get("resume_data") is None:
        profile["resume_data"] = {}
    if "personal_info" not in profile["resume_data"]:
        profile["resume_data"]["personal_info"] = {}

    profile["resume_data"]["personal_info"]["custom_photo"] = photo_url
    update_user_profile(user_id, profile)

    return {"status": "success", "photo_url": photo_url}

# ── Market Analytics Endpoint ───────────────────────────────────────────────
@app.get("/analytics")
def get_analytics():
    """Aggregates job market data for the dashboard."""
    df = data.get('df')
    if df is None:
        raise HTTPException(status_code=500, detail="Database not loaded")

    # 1. In-Demand Roles
    if 'job' in df.columns:
        # Get top 10 most common jobs
        top_roles = df['job'].value_counts().head(10).to_dict()
    else:
        top_roles = {}

    # 2. Trending Skills (extract from tags)
    skills_counter = {}
    if 'tags' in df.columns:
        for tags_str in df['tags'].dropna():
            # simple split by comma if applicable, or just assume tags are space-separated
            # Many times tags look like "Python, SQL, AWS"
            tags_list = [t.strip().title() for t in str(tags_str).split(',') if t.strip()]
            for tag in tags_list:
                # Filter out too long or short tags for cleanliness
                if 2 < len(tag) < 20:
                    skills_counter[tag] = skills_counter.get(tag, 0) + 1
    
    # Sort top 15 skills
    trending_skills = dict(sorted(skills_counter.items(), key=lambda item: item[1], reverse=True)[:15])

    # 3. Work Type Distribution
    if 'work_type' in df.columns:
        work_types = df['work_type'].value_counts().to_dict()
    else:
        # Simulated if missing from local dataset
        work_types = {"Remote": 45, "Hybrid": 35, "On-site": 20}

    # 4. Salary Distribution
    # If the dataset doesn't have explicit salaries, we will generate a simulated realistic distribution
    # based on the roles for the dashboard.
    np.random.seed(42) # For stability across calls
    simulated_salaries = np.random.normal(loc=95000, scale=25000, size=1000)
    simulated_salaries = [int(s) for s in simulated_salaries if 40000 < s < 250000]

    return {
        "top_roles": top_roles,
        "trending_skills": trending_skills,
        "work_types": work_types,
        "salary_data": simulated_salaries,  # Raw numbers to be histogrammed in frontend
        "total_jobs": len(df)
    }

# ── Skill Gap Analyzer Endpoint ─────────────────────────────────────────────
class SkillGapRequest(BaseModel):
    user_id: str
    job_description: str
    job_title: str = ""

@app.post("/api/analyze-skill-gap")
def analyze_skill_gap(req: SkillGapRequest):
    """Analyzes the skill gap between a user's profile and a job description."""
    if req.user_id == "default":
        raise HTTPException(status_code=400, detail="Please login to use the Skill Gap Analyzer.")
        
    profile = get_user_profile(req.user_id)
    resume_data = profile.get("resume_data")
    
    if not resume_data:
        raise HTTPException(status_code=400, detail="No resume found. Please upload a resume in your profile first.")
        
    user_skills = set([s.lower() for s in resume_data.get("skills", [])])
    
    if not req.job_description:
         raise HTTPException(status_code=400, detail="Job description is required for analysis.")
         
    job_skills_raw = extract_skills(req.job_description)
    job_skills = set([s.lower() for s in job_skills_raw])
    
    if not job_skills:
        # If no skills extracted, return empty gap
        return {
            "match_percentage": 100,
            "matched_skills": [],
            "missing_skills": [],
            "recommendations": []
        }
        
    matched_skills = []
    missing_skills = []
    
    for js in job_skills:
        # Find original casing from job_skills_raw
        original_js = next(s for s in job_skills_raw if s.lower() == js)
        if js in user_skills:
            matched_skills.append(original_js)
        else:
            missing_skills.append(original_js)
            
    match_percentage = int((len(matched_skills) / len(job_skills)) * 100) if job_skills else 100
    
    # Generate simple learning recommendations
    recommendations = []
    for skill in missing_skills:
        query = urllib.parse.quote(f"Learn {skill}")
        recommendations.append({
            "skill": skill,
            "url": f"https://www.coursera.org/search?query={query}",
            "platform": "Coursera"
        })
        
    return {
        "match_percentage": match_percentage,
        "matched_skills": sorted(matched_skills),
        "missing_skills": sorted(missing_skills),
        "recommendations": recommendations
    }
