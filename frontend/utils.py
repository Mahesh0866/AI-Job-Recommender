import streamlit as st
import requests
import re
import urllib.parse
import time as _time
import json

API_URL = "http://127.0.0.1:8000"

def bootstrap_auth():
    """
    Initialize auth from query param token (Google redirect) and load /me.
    Stores token in session_state and localStorage (best-effort).
    """
    token = None
    try:
        qp = st.query_params
        raw = qp.get("token") or qp.get("google_token")
        if isinstance(raw, list):
            token = raw[0] if raw else None
        else:
            token = raw
    except Exception:
        token = None

    if token:
        st.session_state.auth_token = token
        # Persist in browser localStorage (best-effort)
        try:
            st.components.v1.html(
                f"<script>localStorage.setItem('jwt_token', {json.dumps(token)});</script>",
                height=0,
            )
        except Exception:
            pass

        # Clear token from URL
        try:
            st.query_params.clear()
        except Exception:
            pass

    # If we have a token, load /me once
    if "auth_token" in st.session_state and st.session_state.auth_token:
        if "user" not in st.session_state:
            try:
                resp = requests.get(
                    f"{API_URL}/me",
                    headers={"Authorization": f"Bearer {st.session_state.auth_token}"},
                    timeout=5,
                )
                if resp.ok:
                    st.session_state.user = resp.json().get("user") or {}
                    st.session_state.user_id = st.session_state.user.get("_id") or st.session_state.get("user_id", "default")
            except Exception:
                pass

_CACHE_TTL = 30  # seconds

def _cache_valid(key):
    """Check if a cache key's TTL is still valid."""
    ts = st.session_state.get(f"{key}_ts", 0)
    return (_time.time() - ts) < _CACHE_TTL

def fetch_user_profile(user_id, force=False):
    """Fetches user profile with 30s TTL cache in session state."""
    if user_id == "default":
        return None

    cache_key = "_cached_user_profile"
    if not force and cache_key in st.session_state and _cache_valid(cache_key):
        return st.session_state[cache_key]

    try:
        resp = requests.get("http://127.0.0.1:8000/user/profile", params={"user_id": user_id}, timeout=3)
        if resp.ok:
            data = resp.json()
            st.session_state[cache_key] = data
            st.session_state[f"{cache_key}_ts"] = _time.time()
            return data
    except Exception:
        # Return stale cache if available
        if cache_key in st.session_state:
            return st.session_state[cache_key]
    return None

def fetch_saved_jobs_cached(user_id, force=False):
    """Fetches saved jobs with 30s TTL cache in session state."""
    if user_id == "default":
        return []

    cache_key = "_cached_saved_jobs"
    if not force and cache_key in st.session_state and _cache_valid(cache_key):
        return st.session_state[cache_key]

    try:
        resp = requests.get("http://127.0.0.1:8000/user/saved_jobs", params={"user_id": user_id}, timeout=3)
        if resp.ok:
            results = resp.json().get("results", [])
            st.session_state[cache_key] = results
            st.session_state[f"{cache_key}_ts"] = _time.time()
            return results
    except Exception:
        if cache_key in st.session_state:
            return st.session_state[cache_key]
    return []

def safe_api_call(method, url, retries=1, toast_on_error=True, **kwargs):
    """Wrapper for API calls with automatic retry and graceful error display."""
    kwargs.setdefault("timeout", 5)
    last_err = None
    for attempt in range(retries + 1):
        try:
            resp = getattr(requests, method)(url, **kwargs)
            return resp
        except Exception as e:
            last_err = e
            if attempt < retries:
                _time.sleep(1.5)
    if toast_on_error:
        try:
            st.toast(f"⚠️ Connection issue, please retry.", icon="🔌")
        except Exception:
            pass
    return None

def render_skeleton_loader(rows=3, style="page"):
    """Shows animated shimmer placeholders while data loads."""
    blocks = ""
    for i in range(rows):
        h = 22 if i == 0 else 16
        w = f"{90 - i * 15}%" if i < 3 else "60%"
        blocks += f'<div class="skeleton" style="height:{h}px;width:{w};margin-bottom:12px;"></div>'
    st.markdown(f'<div style="padding:20px 0;">{blocks}</div>', unsafe_allow_html=True)

def load_css():
    st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

    /* Hide selectbox arrow */
    div[data-baseweb="select"] svg { display: none; }

    /* ── Purple / Blue / Teal Palette ──────────────────────────── */
    :root {
        --bg-dark:      #0b0014;
        --bg-mid:       #110022;
        --bg-card:      #1a0a2e;
        --accent:       #7c3aed;
        --accent-hover: #6d28d9;
        --text-white:   #ffffff;
        --text-light:   rgba(255,255,255,0.90);
        --text-muted:   rgba(255,255,255,0.55);
        --card-bg:      rgba(124,58,237,0.06);
        --card-border:  rgba(124,58,237,0.20);
    }

    /* ── Smooth Animated Gradient Background ──────────────────── */
    @keyframes gradientShift {
        0%   { background-position: 0% 50%; }
        25%  { background-position: 50% 100%; }
        50%  { background-position: 100% 50%; }
        75%  { background-position: 50% 0%; }
        100% { background-position: 0% 50%; }
    }
    @keyframes float {
        0%, 100% { transform: translateY(0); }
        50%      { transform: translateY(-20px); }
    }

    .stApp {
        background: linear-gradient(135deg,
            #0b0014 0%,
            #1a0533 15%,
            #0f1b4d 30%,
            #0c2461 45%,
            #0a3d62 60%,
            #0d6968 75%,
            #134e5e 85%,
            #1a0533 100%
        );
        background-size: 400% 400%;
        animation: gradientShift 20s ease infinite;
        font-family: 'Inter', sans-serif;
    }

    /* Search active class toggled by JS */
    .search-active {}

    /* Noise/Grain texture overlay for depth */
    .stApp::before {
        content: '';
        position: fixed;
        top: 0; left: 0; right: 0; bottom: 0;
        z-index: 0;
        pointer-events: none;
        opacity: 0.035;
        background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 256 256' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='noise'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23noise)'/%3E%3C/svg%3E");
        background-repeat: repeat;
        background-size: 256px 256px;
    }

    /* ── Page Fade-In Transition ────────────────────────────────── */
    @keyframes pageFadeIn {
        from { opacity: 0; transform: translateY(8px); }
        to   { opacity: 1; transform: translateY(0); }
    }

    /* Make content sit above animated background */
    .block-container { 
        position: relative; 
        z-index: 1; 
        padding-top: 70px !important; 
        padding-left: 60px !important;
        transition: padding-left 0.3s cubic-bezier(0.4, 0, 0.2, 1) !important;
        animation: pageFadeIn 0.3s ease both;
    }

    /* ── Anti-Flicker for iframes (Chart.js, components.html) ──── */
    iframe {
        background: transparent !important;
        color-scheme: dark !important;
    }

    /* ── Sidebar Stability ─────────────────────────────────────── */
    section[data-testid="stSidebar"] {
        transition: width 0.3s ease !important;
    }
    section[data-testid="stSidebar"] > div {
        transition: none !important;
    }
    /* Active tab highlight feedback */
    section[data-testid="stSidebar"] .stRadio label:active {
        transform: scale(0.97);
        transition: transform 0.1s ease;
    }

    /* ── Skeleton Shimmer Loader ───────────────────────────────── */
    @keyframes shimmer {
        0%   { background-position: -200% 0; }
        100% { background-position: 200% 0; }
    }
    .skeleton {
        border-radius: 8px;
        background: linear-gradient(90deg, rgba(255,255,255,0.04) 25%, rgba(255,255,255,0.08) 50%, rgba(255,255,255,0.04) 75%);
        background-size: 200% 100%;
        animation: shimmer 1.4s ease infinite;
    }

    /* Push main content to the right when sidebar is open */
    body:has(section[data-testid="stSidebar"]:hover) .block-container {
        padding-left: 280px !important;
    }

    /* ── Fixed Top Bar ───────────────────────────────────────────── */
    #fixed-topbar {
        position: fixed;
        top: 0; left: 0; right: 0;
        height: 58px;
        background: rgba(10, 10, 10, 0.95);
        backdrop-filter: blur(14px);
        -webkit-backdrop-filter: blur(14px);
        border-bottom: 1px solid rgba(255,255,255,0.1);
        z-index: 9999;
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 0 24px;
        box-shadow: 0 2px 16px rgba(0,0,0,0.5);
    }
    #fixed-topbar .brand {
        font-size: 18px;
        font-weight: 800;
        color: #ffffff;
        letter-spacing: -0.5px;
        margin-left: 30px; /* Give space for the hover trigger */
    }
    #fixed-topbar .brand span { color: #cccccc; }
    .topbar-btn {
        display: inline-block;
        padding: 8px 20px;
        border-radius: 8px;
        font-size: 13px;
        font-weight: 700;
        cursor: pointer;
        border: none;
        text-decoration: none;
        transition: all 0.2s ease;
        letter-spacing: 0.2px;
    }
    .topbar-btn-login {
        background: #ffffff;
        color: #111111;
        font-weight: 800;
        box-shadow: 0 2px 12px rgba(255,255,255,0.15);
    }
    .topbar-btn-login:hover {
        background: #dddddd;
        color: #000000;
        box-shadow: 0 4px 20px rgba(255,255,255,0.25);
        transform: translateY(-1px);
    }
    .topbar-btn-save {
        background: rgba(255,255,255,0.25);
        color: #ffffff;
        border: 1px solid rgba(255,255,255,0.55);
    }
    .topbar-btn-save:hover {
        background: rgba(255,255,255,0.40);
        box-shadow: 0 4px 14px rgba(255,255,255,0.25);
        transform: translateY(-1px);
    }
    .topbar-btn-logout {
        background: rgba(255,255,255,0.1);
        color: #ffffff;
        border: 1px solid rgba(255,255,255,0.25);
    }
    /* Profile avatar button (topbar + sidebar) */
    .profile-avatar-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 40px;
        height: 40px;
        border-radius: 50%;
        overflow: hidden;
        border: 2px solid rgba(255,255,255,0.5);
        cursor: pointer;
        text-decoration: none;
        padding: 0;
        background: #b6e3f4;
        transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
        box-shadow: 0 2px 10px rgba(255,255,255,0.15);
        outline: none;
    }
    .profile-avatar-btn:hover {
        border-color: #ffffff;
        box-shadow: 0 4px 20px rgba(255,255,255,0.35);
        transform: scale(1.08);
    }
    .profile-avatar-btn img {
        width: 36px;
        height: 36px;
        border-radius: 50%;
        display: block;
        object-fit: cover;
    }
    /* Sidebar profile avatar */
    .sidebar-avatar-btn {
        display: flex;
        align-items: center;
        justify-content: center;
        width: 48px;
        height: 48px;
        border-radius: 50%;
        overflow: hidden;
        border: 2px solid rgba(255,255,255,0.5);
        cursor: pointer;
        text-decoration: none;
        margin: 0 auto;
        transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
        box-shadow: 0 2px 10px rgba(255,255,255,0.15);
        background: #b6e3f4;
    }
    .sidebar-avatar-btn:hover {
        border-color: #ffffff;
        box-shadow: 0 4px 20px rgba(255,255,255,0.35);
        transform: scale(1.08);
    }
    .sidebar-avatar-btn img {
        width: 44px;
        height: 44px;
        border-radius: 50%;
        display: block;
        object-fit: cover;
    }

    /* Top-right profile chip (avatar + name as one clickable button) */
    .profile-chip {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        padding: 4px 12px;
        border-radius: 999px;
        background: #ffffff;
        color: #111111 !important;
        text-decoration: none;
        font-size: 11px;
        font-weight: 600;
        box-shadow: 0 2px 10px rgba(0,0,0,0.25);
    }
    .profile-chip-avatar {
        width: 32px;
        height: 32px;
        border-radius: 50%;
        border: 2px solid rgba(0,0,0,0.1);
        display: block;
        object-fit: cover;
    }
    .profile-chip-name {
        max-width: 90px;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }

    /* Sidebar profile chip */
    .sidebar-profile-chip {
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        padding: 8px 16px;
        border-radius: 999px;
        background: rgba(255,255,255,0.08);
        text-decoration: none;
    }
    .sidebar-profile-avatar {
        width: 44px;
        height: 44px;
        border-radius: 50%;
        border: 2px solid rgba(255,255,255,0.6);
        margin-bottom: 4px;
        object-fit: cover;
    }
    .sidebar-profile-name {
        color: rgba(255,255,255,0.8);
        font-size: 11px;
    }


    /* ── Sidebar: Hover to Open Navigation ───────────────────────────────── */
    /* The sidebar section is hidden off-screen by default */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #1a1a1a 0%, #222222 100%) !important;
        position: fixed !important;
        top: 58px !important;
        left: 0 !important;
        bottom: 0 !important;
        width: 260px !important;
        min-width: 260px !important;
        transform: translateX(-240px) !important; /* Hide mostly off-screen */
        transition: transform 0.3s cubic-bezier(0.4, 0, 0.2, 1) !important;
        z-index: 999999 !important;
        overflow: visible !important;
        border-right: 2px solid rgba(255,255,255,0.25) !important;
    }
    
    /* Reveal sidebar on hover */
    section[data-testid="stSidebar"]:hover {
        transform: translateX(0px) !important;
    }
    
    /* Add a visual hint that the sidebar is there */
    section[data-testid="stSidebar"]::after {
        content: '❯';
        position: absolute;
        right: -14px;
        top: 50%;
        transform: translateY(-50%);
        background: rgba(40,40,40,1);
        color: white;
        padding: 10px 4px 10px 6px;
        border-radius: 0 8px 8px 0;
        font-size: 10px;
        border: 1px solid rgba(255,255,255,0.2);
        border-left: none;
        pointer-events: none;
        opacity: 1;
        transition: opacity 0.2s ease;
    }
    
    section[data-testid="stSidebar"]:hover::after {
        opacity: 0; /* Hide icon when opened */
    }

    /* All inner sidebar wrappers - allow clicks and overflow */
    section[data-testid="stSidebar"] > div,
    section[data-testid="stSidebar"] > div > div,
    section[data-testid="stSidebar"] > div > div > div,
    section[data-testid="stSidebar"] *,
    [data-testid="stSidebarHeader"],
    [data-testid="stSidebarContent"],
    [data-testid="stSidebarUserContent"],
    [data-testid="stSidebarNav"],
    [data-testid="stSidebarNav"] a,
    [data-testid="stSidebarNav"] li,
    [data-testid="stSidebarNav"] ul {
        background: transparent !important;
        background-color: transparent !important;
        width: 100% !important;
        min-width: 0 !important;
        max-width: 100% !important;
        overflow: visible !important;
        pointer-events: auto !important;
    }
    /* Ensure sidebar nav links are clickable above everything */
    section[data-testid="stSidebar"] a,
    section[data-testid="stSidebar"] button {
        pointer-events: auto !important;
        cursor: pointer !important;
        position: relative !important;
        z-index: 999999 !important;
    }

    /* Ensure the Streamlit main app view container does NOT block the sidebar */
    [data-testid="stAppViewContainer"],
    [data-testid="stAppViewBlockContainer"],
    .appview-container,
    .main,
    .block-container,
    [data-testid="stMain"] {
        z-index: 1 !important;
    }

    /* Hide the black top-of-page Streamlit toolbar completely */
    [data-testid="stHeader"],
    header[data-testid="stHeader"],
    [data-testid="stDecoration"],
    [data-testid="stToolbar"],
    [data-testid="stStatusWidget"] {
        display: none !important;
        height: 0 !important;
        overflow: hidden !important;
    }
    /* Hide the default Streamlit sidebar collapse/expand buttons */
    [data-testid="stSidebarCollapseButton"],
    [data-testid="collapsedControl"] {
        display: none !important;
    }

    /* Sidebar text / links */
    section[data-testid="stSidebar"] a { color: rgba(255,255,255,0.9) !important; }
    section[data-testid="stSidebar"] span,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] li { color: rgba(255,255,255,0.82) !important; }
    
    /* Hide the 3_Profile page from top default nav list (we show it as custom bottom button) */
    div[data-testid="stSidebarNav"] a[href$="Profile"] {
        display: none !important;
    }

    [data-testid="stSidebarNav"] a[aria-selected="true"],
    [data-testid="stSidebarNav"] a:hover {
        background: rgba(255,255,255,0.14) !important;
        border-radius: 8px !important;
    }

    /* Pin user content (our buttons) to absolute bottom of sidebar */
    [data-testid="stSidebarUserContent"] {
        position: absolute !important;
        bottom: 30px !important;
        left: 0 !important;
        width: 100% !important;
        padding: 0 24px !important;
        box-sizing: border-box !important;
        z-index: 999999 !important;
        pointer-events: auto !important;
    }

    /* Style for the custom profile bottom button */
    .bottom-profile-btn {
        display: flex;
        align-items: center;
        gap: 10px;
        text-decoration: none !important;
        padding: 8px 10px;
        background: rgba(255,255,255,0.05);
        border: 1px solid rgba(255,255,255,0.12);
        border-radius: 10px;
        color: white !important;
        transition: all 0.2s ease;
        margin-bottom: 8px;
    }
    .bottom-profile-btn:hover {
        background: rgba(255,255,255,0.10);
        border-color: rgba(255,255,255,0.25);
    }
    .bottom-profile-btn img {
        width: 28px !important;
        height: 28px !important;
        max-width: 28px !important;
        max-height: 28px !important;
        min-width: 28px !important;
        min-height: 28px !important;
        border-radius: 50% !important;
        background: #1a0a2e;
        object-fit: cover !important;
        flex-shrink: 0 !important;
    }
    /* Compact sidebar buttons (My Profile / Logout) */
    [data-testid="stSidebarUserContent"] .stButton > button {
        font-size: 11px !important;
        padding: 4px 6px !important;
        min-height: 30px !important;
        height: 30px !important;
        border-radius: 6px !important;
    }
    /* Sidebar button text must be black (on white button bg) */
    section[data-testid="stSidebar"] .stButton > button,
    section[data-testid="stSidebar"] .stButton > button span,
    section[data-testid="stSidebar"] .stButton > button p {
        color: #111111 !important;
    }

    /* Sidebar Login/Register button: dark white */
    section[data-testid="stSidebar"] .stButton > button {
        background: rgba(255,255,255,0.92) !important;
        border: 1px solid rgba(255,255,255,0.20) !important;
        box-shadow: 0 6px 22px rgba(0,0,0,0.25) !important;
        font-weight: 800 !important;
        border-radius: 10px !important;
    }
    section[data-testid="stSidebar"] .stButton > button:hover {
        background: #ffffff !important;
        transform: translateY(-1px) !important;
        box-shadow: 0 10px 26px rgba(0,0,0,0.28) !important;
    }
    /* Reduce gap between sidebar columns for buttons */
    [data-testid="stSidebarUserContent"] [data-testid="stHorizontalBlock"] {
        gap: 6px !important;
    }

    /* ── ALL Text Inputs & Search Boxes ──────────────────────────── */
    .stTextInput input,
    .stTextInput textarea,
    input[type="text"],
    input[type="password"],
    input[type="email"],
    textarea,
    [data-baseweb="input"] input,
    [data-baseweb="textarea"] textarea {
        background: rgba(255,255,255,0.05) !important;
        color: #ffffff !important;
        border: 1px solid rgba(255,255,255,0.15) !important;
        border-radius: 10px !important;
        caret-color: #ffffff !important;
    }
    .stTextInput input:focus,
    input[type="text"]:focus,
    input[type="password"]:focus,
    [data-baseweb="input"] input:focus {
        border-color: #ffffff !important;
        box-shadow: 0 0 0 2px rgba(255,255,255,0.15) !important;
        background: rgba(255,255,255,0.08) !important;
    }
    .stTextInput input::placeholder,
    input::placeholder { color: rgba(255,255,255,0.35) !important; }

    /* File Uploader override to remove white background */
    [data-testid="stFileUploader"] section {
        background: rgba(255,255,255,0.05) !important;
        border: 2px dashed rgba(255,255,255,0.2) !important;
        border-radius: 12px !important;
    }
    [data-testid="stFileUploader"] section * {
        background: transparent !important;
        color: #ffffff !important;
    }
    [data-testid="stFileUploader"] section button {
        background: rgba(255,255,255,0.1) !important;
        color: #ffffff !important;
    }
    [data-testid="stFileUploader"] > div {
        background: transparent !important;
    }

    /* st-keyup / st_keyup input override */
    [data-testid="stTextInput"] input,
    .stTextInput > div > div > input {
        background: rgba(255,255,255,0.05) !important;
        color: #ffffff !important;
        border: 1px solid rgba(255,255,255,0.12) !important;
        border-radius: 12px !important;
        font-size: 15px !important;
        padding: 12px 16px !important;
    }

    /* st_keyup custom component iframe container */
    [data-testid="stCustomComponentV1"] iframe,
    iframe[title*="st_keyup"],
    .stCustomComponentV1 iframe {
        background: rgba(255,255,255,0.05) !important;
        border-radius: 12px !important;
        border: 1px solid rgba(255,255,255,0.12) !important;
    }
    [data-testid="stCustomComponentV1"],
    .stCustomComponentV1 {
        background: transparent !important;
    }
    /* Input label text */
    .stTextInput label, label { color: rgba(255,255,255,0.6) !important; }

    /* ── Login/Register Dialog (Modal) ───────────────────────────── */
    [data-testid="stDialog"] [data-testid="stDialogContent"],
    [role="dialog"] {
        background: linear-gradient(135deg, #1a1a1a 0%, #222222 100%) !important;
        border: 1px solid rgba(255,255,255,0.1) !important;
        border-radius: 20px !important;
        box-shadow: 0 24px 60px rgba(0,0,0,0.7) !important;
        color: #ffffff !important;
    }
    /* Dialog header / title */
    [data-testid="stDialog"] h1,
    [data-testid="stDialog"] h2,
    [data-testid="stDialog"] h3,
    [role="dialog"] h1, [role="dialog"] h2, [role="dialog"] h3 {
        color: #ffffff !important;
    }
    /* Dialog info / warning banners */
    [data-testid="stDialog"] [data-testid="stAlert"],
    [role="dialog"] [data-testid="stAlert"] {
        background: rgba(255,255,255,0.05) !important;
        border: 1px solid rgba(255,255,255,0.1) !important;
        border-radius: 10px !important;
        color: rgba(255,255,255,0.9) !important;
    }
    /* Dialog form submit button (Login/Register) */
    [data-testid="stDialog"] .stFormSubmitButton button,
    [role="dialog"] .stFormSubmitButton button,
    [data-testid="stDialog"] .stButton button,
    [role="dialog"] .stButton button {
        background: #ffffff !important;
        color: #111111 !important;
        border: none !important;
        font-weight: 700 !important;
        border-radius: 10px !important;
        padding: 0.6rem 1.4rem !important;
        box-shadow: 0 4px 16px rgba(255,255,255,0.15) !important;
        width: 100% !important;
    }
    [data-testid="stDialog"] .stFormSubmitButton button:hover,
    [role="dialog"] .stFormSubmitButton button:hover {
        background: #dddddd !important;
        box-shadow: 0 6px 24px rgba(255,255,255,0.25) !important;
    }

    /* Login/Register tabs: remove round "bubble" styling */
    [data-testid="stDialog"] [data-baseweb="tab-list"],
    [role="dialog"] [data-baseweb="tab-list"] {
        background: transparent !important;
        border: none !important;
        border-radius: 0 !important;
        padding: 0 !important;
        gap: 10px !important;
    }
    [data-testid="stDialog"] [data-baseweb="tab"],
    [role="dialog"] [data-baseweb="tab"] {
        border-radius: 0 !important;
        overflow: visible !important;
    }
    [data-testid="stDialog"] [data-baseweb="tab"] button,
    [role="dialog"] [data-baseweb="tab"] button {
        border-radius: 8px !important;
        background: transparent !important;
        color: rgba(255,255,255,0.75) !important;
        border: 1px solid rgba(255,255,255,0.14) !important;
        font-weight: 700 !important;
        padding: 8px 14px !important;
    }
    [data-testid="stDialog"] [data-baseweb="tab"] button[aria-selected="true"],
    [role="dialog"] [data-baseweb="tab"] button[aria-selected="true"] {
        background: rgba(255,255,255,0.92) !important;
        color: #111111 !important;
        border: 1px solid rgba(255,255,255,0.92) !important;
    }

    /* Search bar: default transparent-ish, becomes white when active */
    body.search-active [data-testid="stTextInput"] input,
    body.search-active .stTextInput > div > div > input,
    body.search-active [data-baseweb="input"] input {
        background: #ffffff !important;
        color: #111111 !important;
        border: 1px solid rgba(255,255,255,0.9) !important;
        caret-color: #111111 !important;
    }
    body.search-active input::placeholder {
        color: rgba(0,0,0,0.45) !important;
    }

    /* ── Link Buttons (Apply Now etc.) ───────────────────────────── */
    [data-testid="stLinkButton"] a {
        background: rgba(255,255,255,0.1) !important;
        color: #ffffff !important;
        border: 1px solid rgba(255,255,255,0.2) !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        transition: all 0.2s ease !important;
        box-shadow: 0 2px 8px rgba(0,0,0,0.2) !important;
    }
    [data-testid="stLinkButton"] a:hover {
        background: rgba(255,255,255,0.2) !important;
        box-shadow: 0 4px 12px rgba(255,255,255,0.1) !important;
        transform: translateY(-2px) !important;
    }

    /* ── Spinner / Status text ───────────────────────────────────── */
    .stSpinner > div, .stSpinner p { color: #ffffff !important; }
    [data-testid="stStatusWidget"] { color: rgba(255,255,255,0.7) !important; }

    /* ── Success / Info / Warning / Error boxes ──────────────────── */
    [data-testid="stAlert"] {
        border-radius: 12px !important;
        border: none !important;
    }

    /* ── App Title ───────────────────────────────────────────────── */
    @keyframes titleGlow {
        0%, 100% { text-shadow: 0 0 20px rgba(255,255,255,0.15); }
        50%      { text-shadow: 0 0 50px rgba(255,255,255,0.3), 0 0 80px rgba(255,255,255,0.08); }
    }
    .app-title {
        font-size: 42px;
        font-weight: 800;
        color: #ffffff;
        letter-spacing: -1px;
        margin: 0 0 4px 0;
        animation: titleGlow 3s ease-in-out infinite;
    }
    .app-title span { color: #cccccc; }

    /* ── Streamlit Buttons (general) ────────────────────────────── */
    .stButton > button {
        background: rgba(255,255,255,0.1) !important;
        color: #ffffff !important;
        border: 1px solid rgba(255,255,255,0.2) !important;
        border-radius: 8px !important;
        padding: 0.5rem 1.2rem !important;
        font-weight: 600 !important;
        font-size: 13px !important;
        cursor: pointer !important;
        transition: all 0.2s ease !important;
        box-shadow: 0 2px 8px rgba(0,0,0,0.2) !important;
    }
    .stButton > button:hover {
        background: rgba(255,255,255,0.2) !important;
        box-shadow: 0 4px 12px rgba(255,255,255,0.1) !important;
        transform: translateY(-2px) !important;
    }

    .app-subtitle {
        color: var(--text-light);
        font-size: 15px;
        margin: 0 0 28px 0;
    }

    /* ── Job Cards ───────────────────────────────────────────────── */
    @keyframes cardFadeIn {
        from { opacity: 0; transform: translateY(20px); }
        to   { opacity: 1; transform: translateY(0); }
    }
    .job-card {
        background: rgba(255,255,255,.05);
        backdrop-filter: blur(10px);
        border: 1px solid rgba(255,255,255,.08);
        border-radius: 14px;
        padding: 18px;
        height: 480px;
        display: flex;
        flex-direction: column;
        gap: 8px;
        transition: transform .3s ease, box-shadow .3s ease, border-color .3s ease;
        overflow: hidden;
        box-sizing: border-box;
        margin-bottom: 16px;
        animation: cardFadeIn .5s ease both;
    }
    .job-card:hover {
        transform: translateY(-6px);
        box-shadow: 0 16px 40px rgba(255,255,255,.06), 0 0 0 1px rgba(255,255,255,.15);
        border-color: rgba(255,255,255,.2);
    }
    .job-title {
        color: #ffffff;
        font-size: 16px;
        font-weight: 700;
        line-height: 1.35;
        display: -webkit-box;
        -webkit-line-clamp: 2;
        -webkit-box-orient: vertical;
        overflow: hidden;
        margin: 0;
        flex-shrink: 0;
    }
    .job-meta {
        color: rgba(255,255,255,.6);
        font-size: 12px;
        flex-shrink: 0;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .job-score {
        color: #cccccc;
        font-size: 13px;
        font-weight: 600;
        flex-shrink: 0;
    }
    .job-snapshot {
        background: rgba(255,255,255,.04);
        border-left: 3px solid #888888;
        padding: 6px 10px;
        border-radius: 4px;
        font-size: 12px;
        color: rgba(255,255,255,.6);
        flex-shrink: 0;
        display: -webkit-box;
        -webkit-line-clamp: 2;
        -webkit-box-orient: vertical;
        overflow: hidden;
    }
    .job-desc {
        flex: 1 1 0;
        overflow-y: auto;
        background: rgba(255,255,255,.03);
        border-radius: 8px;
        padding: 10px;
        font-size: 12px;
        color: rgba(255,255,255,.6);
        line-height: 1.55;
    }
    .job-desc::-webkit-scrollbar { width: 4px; }
    .job-desc::-webkit-scrollbar-track { background: transparent; }
    .job-desc::-webkit-scrollbar-thumb { background: #555555; border-radius: 4px; }

    .apply-btn {
        display: block;
        text-align: center;
        background: rgba(255,255,255,.06);
        color: #ffffff;
        border: 1px solid rgba(255,255,255,.2);
        padding: 8px 0;
        border-radius: 8px;
        text-decoration: none;
        font-size: 13px;
        font-weight: 600;
        flex-shrink: 0;
        transition: all .25s ease;
    }
    .apply-btn:hover {
        background: #ffffff;
        color: #111111;
        border-color: #ffffff;
        box-shadow: 0 4px 16px rgba(255,255,255,.15);
    }
    
    /* ── Profile Sections & Upload UI ────────────────────────────── */
    .profile-container {
        position: relative;
        z-index: 10;
    }
    .resume-score-watermark {
        position: fixed;
        right: 40px;
        top: 15vh;
        z-index: 0;
        text-align: right;
        opacity: 0.08;
        pointer-events: none;
        user-select: none;
    }
    .resume-score-num {
        font-size: 240px;
        font-weight: 800;
        line-height: 0.8;
        background: linear-gradient(135deg, #ffffff, #666666);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        letter-spacing: -8px;
    }
    .resume-score-label {
        font-size: 32px;
        font-weight: 700;
        color: #cccccc;
        text-transform: uppercase;
        letter-spacing: 10px;
        margin-top: 10px;
        margin-right: 15px;
    }
    
    @keyframes sectionSlideIn {
        from { opacity: 0; transform: translateX(-15px); }
        to   { opacity: 1; transform: translateX(0); }
    }
    .profile-section {
        background: rgba(255,255,255,.04);
        backdrop-filter: blur(12px);
        border: 1px solid rgba(255,255,255,.1);
        border-radius: 16px;
        padding: 22px 24px;
        margin-bottom: 20px;
        animation: sectionSlideIn .4s ease both;
        position: relative;
        overflow: hidden;
        z-index: 10;
        box-shadow: 0 10px 30px rgba(0,0,0,0.3);
    }
    .profile-section::before {
        content: '';
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 3px;
        background: linear-gradient(90deg, #ffffff, #555555, #ffffff);
        background-size: 200% auto;
        animation: gradientShift 3s ease infinite;
        border-radius: 16px 16px 0 0;
    }
    .profile-section h3 {
        color: #ffffff;
        margin: 4px 0 16px 0;
        font-size: 16px;
        font-weight: 700;
        letter-spacing: -.2px;
    }
    .skill-tag {
        display: inline-block;
        background: rgba(255,255,255,.08);
        color: #ffffff;
        border: 1px solid rgba(255,255,255,.2);
        border-radius: 20px;
        padding: 5px 14px;
        font-size: 12px;
        font-weight: 500;
        margin: 3px 5px 3px 0;
        transition: all .2s ease;
    }
    .skill-tag:hover {
        background: rgba(255,255,255,.15);
        transform: translateY(-1px);
        box-shadow: 0 2px 8px rgba(255,255,255,.1);
    }
    .role-tag {
        display: inline-block;
        background: rgba(255,255,255,.08);
        color: #cccccc;
        border: 1px solid rgba(255,255,255,.15);
        border-radius: 20px;
        padding: 5px 14px;
        font-size: 12px;
        font-weight: 600;
        margin: 3px 5px 3px 0;
        transition: all .2s ease;
    }
    .role-tag:hover { background: rgba(255,255,255,.15); transform: translateY(-1px); }
    .exp-item, .edu-item {
        background: rgba(255,255,255,.04);
        border: 1px solid rgba(255,255,255,.08);
        border-radius: 10px;
        padding: 12px 16px;
        margin-bottom: 10px;
        font-size: 13px;
        color: var(--text-light);
        transition: border-color .2s ease;
    }
    .exp-item:hover, .edu-item:hover { border-color: rgba(255,255,255,.25); }
    .exp-item strong, .edu-item strong { color: #ffffff; }
    .exp-duration, .edu-year { color: var(--text-muted); font-size: 11px; margin-top: 4px; }
    .info-row {
        display: flex;
        align-items: baseline;
        padding: 8px 0;
        border-bottom: 1px solid rgba(255,255,255,.06);
        font-size: 13px;
    }
    .info-row:last-child { border-bottom: none; }
    .info-label {
        color: var(--text-muted);
        min-width: 120px;
        flex-shrink: 0;
        font-weight: 600;
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: .5px;
    }
    .info-value { color: #ffffff; word-break: break-word; font-weight: 500; }
    @keyframes pulse { 0%, 100% { border-color: rgba(255,255,255,.1); } 50% { border-color: rgba(255,255,255,.3); } }
    .upload-zone {
        text-align: center;
        padding: 70px 20px;
        background: rgba(255,255,255,.03);
        border: 2px dashed rgba(255,255,255,.15);
        border-radius: 20px;
        margin-top: 20px;
        animation: pulse 3s ease-in-out infinite;
        backdrop-filter: blur(10px);
    }
    .section-heading {
        font-size: 22px;
        font-weight: 700;
        color: #ffffff;
        margin: 10px 0 6px 0;
        position: relative;
        display: inline-block;
    }
    .section-heading::after {
        content: '';
        position: absolute;
        bottom: -4px; left: 0;
        width: 60px; height: 3px;
        background: linear-gradient(90deg, var(--accent-yellow), #6b79ff);
    .skill-matched {
        display: inline-block;
        background: rgba(46, 204, 113, 0.15);
        color: #2ecc71;
        border: 1px solid rgba(46, 204, 113, 0.3);
        border-radius: 20px;
        padding: 5px 14px;
        font-size: 12px;
        font-weight: 500;
        margin: 3px 5px 3px 0;
    }
    .skill-missing {
        display: inline-block;
        background: rgba(231, 76, 60, 0.15);
        color: #e74c3c;
        border: 1px solid rgba(231, 76, 60, 0.3);
        border-radius: 20px;
        padding: 5px 14px;
        font-size: 12px;
        font-weight: 500;
        margin: 3px 5px 3px 0;
    }
    </style>

    <!-- Animated Background Canvas -->
    <canvas id="bg-canvas" style="
        position:fixed; top:0; left:0; width:100vw; height:100vh;
        z-index:0; pointer-events:none;
    "></canvas>

    <script>
    (function(){
        if(window._bgAnimRunning) return;
        window._bgAnimRunning = true;

        const canvas = document.getElementById('bg-canvas');
        if(!canvas) return;
        const ctx = canvas.getContext('2d');

        let W, H;
        function resize(){
            W = canvas.width = window.innerWidth;
            H = canvas.height = window.innerHeight;
        }
        resize();
        window.addEventListener('resize', resize);

        // --- Particles ---
        const PARTICLE_COUNT = 60;
        const particles = [];
        for(let i=0; i<PARTICLE_COUNT; i++){
            particles.push({
                x: Math.random()*W,
                y: Math.random()*H,
                r: Math.random()*2 + 0.5,
                vx: (Math.random()-0.5)*0.4,
                vy: (Math.random()-0.5)*0.4,
                alpha: Math.random()*0.35 + 0.05
            });
        }

        // --- Geometric shapes ---
        const SHAPE_COUNT = 6;
        const shapes = [];
        for(let i=0; i<SHAPE_COUNT; i++){
            shapes.push({
                x: Math.random()*W,
                y: Math.random()*H,
                size: Math.random()*40 + 20,
                rotation: Math.random()*Math.PI*2,
                rotSpeed: (Math.random()-0.5)*0.005,
                vx: (Math.random()-0.5)*0.2,
                vy: (Math.random()-0.5)*0.15,
                sides: Math.floor(Math.random()*3) + 3,
                alpha: Math.random()*0.04 + 0.015
            });
        }

        let time = 0;

        function drawShape(s){
            ctx.save();
            ctx.translate(s.x, s.y);
            ctx.rotate(s.rotation);
            ctx.strokeStyle = 'rgba(255,255,255,' + s.alpha + ')';
            ctx.lineWidth = 1;
            ctx.beginPath();
            for(let i=0; i<=s.sides; i++){
                const angle = (i/s.sides)*Math.PI*2;
                const px = Math.cos(angle)*s.size;
                const py = Math.sin(angle)*s.size;
                if(i===0) ctx.moveTo(px, py);
                else ctx.lineTo(px, py);
            }
            ctx.closePath();
            ctx.stroke();
            ctx.restore();
        }

        function animate(){
            time += 0.003;
            ctx.clearRect(0, 0, W, H);

            // Subtle gradient background wash
            const hue1 = 0;
            const hue2 = 0;
            const shift = Math.sin(time)*10;
            const grd = ctx.createRadialGradient(
                W*0.3 + Math.sin(time*0.7)*100, H*0.3 + Math.cos(time*0.5)*80, 0,
                W*0.5, H*0.5, Math.max(W,H)*0.8
            );
            grd.addColorStop(0, 'rgba('+(20+shift)+','+(20+shift)+','+(25+shift)+',0.6)');
            grd.addColorStop(1, 'rgba(10,10,10,0)');
            ctx.fillStyle = grd;
            ctx.fillRect(0, 0, W, H);

            // Draw connecting lines between nearby particles
            for(let i=0; i<particles.length; i++){
                for(let j=i+1; j<particles.length; j++){
                    const dx = particles[i].x - particles[j].x;
                    const dy = particles[i].y - particles[j].y;
                    const dist = Math.sqrt(dx*dx + dy*dy);
                    if(dist < 150){
                        ctx.strokeStyle = 'rgba(255,255,255,' + (0.04*(1-dist/150)) + ')';
                        ctx.lineWidth = 0.5;
                        ctx.beginPath();
                        ctx.moveTo(particles[i].x, particles[i].y);
                        ctx.lineTo(particles[j].x, particles[j].y);
                        ctx.stroke();
                    }
                }
            }

            // Draw particles
            for(const p of particles){
                p.x += p.vx;
                p.y += p.vy;
                if(p.x < 0) p.x = W;
                if(p.x > W) p.x = 0;
                if(p.y < 0) p.y = H;
                if(p.y > H) p.y = 0;

                ctx.beginPath();
                ctx.arc(p.x, p.y, p.r, 0, Math.PI*2);
                ctx.fillStyle = 'rgba(255,255,255,' + p.alpha + ')';
                ctx.fill();
            }

            // Draw geometric shapes
            for(const s of shapes){
                s.x += s.vx;
                s.y += s.vy;
                s.rotation += s.rotSpeed;
                if(s.x < -60) s.x = W+60;
                if(s.x > W+60) s.x = -60;
                if(s.y < -60) s.y = H+60;
                if(s.y > H+60) s.y = -60;
                drawShape(s);
            }

            requestAnimationFrame(animate);
        }
        animate();
    })();
    </script>
    """, unsafe_allow_html=True)

    # Toggle search-active class on <body> so CSS can switch input to white after search starts
    try:
        active = bool(st.session_state.get("_search_active", False))
        st.components.v1.html(
            f"<script>document.body.classList.toggle('search-active', {str(active).lower()});</script>",
            height=0,
        )
    except Exception:
        pass

@st.dialog("User Access")
def login_modal():
    tab1, tab2 = st.tabs(["Login", "Register"])

    # Google OAuth redirect helper (works inside dialogs/iframes)
    def _google_redirect_script():
        url = "http://127.0.0.1:8000/auth/google/login"
        return f"""
        <script>
        (function(){{
          var u = {json.dumps(url)};
          try {{ window.top.location.href = u; return; }} catch(e){{}}
          try {{ window.parent.location.href = u; return; }} catch(e){{}}
          window.location.href = u;
        }})();
        </script>
        """

    def _google_button_html(label: str):
        url = "http://127.0.0.1:8000/auth/google/login"
        return f"""
        <a href="{url}" onclick="try{{window.top.location.href='{url}';return false;}}catch(e){{}}"
           style="display:flex;align-items:center;justify-content:center;gap:10px;
                  padding:10px 16px;border:1px solid #dadce0;border-radius:10px;
                  background:#fff;color:#3c4043;font-size:14px;font-weight:600;
                  text-decoration:none;cursor:pointer;transition:background .2s;">
            <img src="https://www.gstatic.com/firebasejs/ui/2.0.0/images/auth/google.svg" width="20" height="20" />
            {label}
        </a>
        """
    
    with tab1:
        st.info("Log in with your email and password.")
        with st.form("login_form"):
            ui_email = st.text_input("Email", placeholder="e.g. mahesh@gmail.com", key="login_email")
            ui_pwd = st.text_input("Password", type="password", placeholder="Enter password", key="login_pwd")
            submitted = st.form_submit_button("Log In")
            
            if submitted:
                if not ui_email or not ui_pwd:
                    st.error("Please enter both email and password.")
                else:
                    try:
                        resp = requests.post(
                            "http://127.0.0.1:8000/auth/login",
                            json={"email": ui_email, "password": ui_pwd},
                            timeout=8,
                        )
                        data = resp.json()
                        if resp.ok and data.get("access_token"):
                            token = data.get("access_token")
                            user = data.get("user") or {}
                            st.session_state.auth_token = token
                            st.session_state.user = user
                            st.session_state.user_id = user.get("_id") or ui_email
                            if "saved_jobs_initialized" in st.session_state:
                                del st.session_state["saved_jobs_initialized"]
                            # best-effort: persist token in browser localStorage
                            st.components.v1.html(
                                f"<script>localStorage.setItem('jwt_token', {json.dumps(token)});</script>",
                                height=0,
                            )
                            st.success("Logged in successfully.")
                            st.switch_page("Search_Jobs.py")
                        else:
                            st.error(data.get("detail", "Login failed."))
                    except Exception as e:
                        st.error(f"Connection error: {e}")
                        
        st.markdown("<div style='text-align: center; margin: 10px 0; color: #888;'>OR</div>", unsafe_allow_html=True)
        st.markdown(_google_button_html("Continue with Google"), unsafe_allow_html=True)
                        
    with tab2:
        st.info("Create a new account.")
        with st.form("register_form"):
            reg_name = st.text_input("Full Name", placeholder="e.g. Mahesh Ghediya", key="reg_name")
            reg_email = st.text_input("Email", placeholder="e.g. mahesh@gmail.com", key="reg_email")
            reg_pwd = st.text_input("Password (min 6 chars)", type="password", placeholder="Create password", key="reg_pwd")
            reg_phone = st.text_input("Phone Number", placeholder="e.g. 9106888059", key="reg_phone")
            reg_gender = st.selectbox("Gender", ["", "male", "female", "other"], key="reg_gender")
            reg_address = st.text_input("Address (optional)", key="reg_address")
            reg_linkedin = st.text_input("LinkedIn (optional)", key="reg_linkedin")
            reg_github = st.text_input("GitHub (optional)", key="reg_github")
            reg_submitted = st.form_submit_button("Register")
            
            if reg_submitted:
                if not reg_name or not reg_email or not reg_pwd:
                    st.error("Name, email, and password are required.")
                elif len(reg_pwd) < 6:
                    st.error("Password must be at least 6 characters.")
                else:
                    try:
                        payload = {
                            "name": reg_name,
                            "email": reg_email,
                            "password": reg_pwd,
                            "phone": reg_phone,
                            "gender": reg_gender,
                            "address": reg_address,
                            "linkedin": reg_linkedin,
                            "github": reg_github,
                            "photo_url": "",
                            "avatar_type": reg_gender if reg_gender in ("male", "female") else "male",
                        }
                        resp = requests.post(
                            "http://127.0.0.1:8000/auth/register",
                            json=payload, 
                            timeout=10
                        )
                        data = resp.json()
                        if resp.ok and data.get("access_token"):
                            token = data.get("access_token")
                            user = data.get("user") or {}
                            st.session_state.auth_token = token
                            st.session_state.user = user
                            st.session_state.user_id = user.get("_id") or reg_email
                            if "saved_jobs_initialized" in st.session_state:
                                del st.session_state["saved_jobs_initialized"]
                            st.components.v1.html(
                                f"<script>localStorage.setItem('jwt_token', {json.dumps(token)});</script>",
                                height=0,
                            )
                            st.success("Registered successfully.")
                            st.switch_page("Search_Jobs.py")
                        else:
                            st.error(data.get("detail", "Registration failed."))
                    except Exception as e:
                        st.error(f"Connection error: {e}")

        st.markdown("<div style='text-align: center; margin: 10px 0; color: #888;'>OR</div>", unsafe_allow_html=True)
        st.markdown(_google_button_html("Continue with Google"), unsafe_allow_html=True)

def clear_user_session():
    """Wipes all user-specific data from session state on logout."""
    st.session_state.user_id = "default"
    keys_to_clear = [
        "gender", "custom_photo", "google_name", "google_picture", 
        "saved_jobs_initialized", "_upload_resume_result", 
        "_upload_resume_fp", "_upload_resume_name", "_last_resume_fp"
    ]
    for k in keys_to_clear:
        if k in st.session_state:
            del st.session_state[k]

def render_login_button():
    """Simple top navigation bar: Brand (left) | Login / Profile button (right)."""

    if "user_id" not in st.session_state:
        st.session_state.user_id = "default"

    # Initialize auth (token from URL -> /me)
    bootstrap_auth()

    user_id = st.session_state.user_id
    is_logged_in = user_id != "default"

    # Handle logout via query params
    params = st.query_params
    if params.get("logout") == "1":
        clear_user_session()
        st.query_params.clear()
        st.rerun()

    # ─── TOPBAR LAYOUT (FIXED FULL-WIDTH) ──────────────────────────────
    st.markdown(f'''
        <div id="fixed-topbar">
            <div class="brand">AI <span>Jobs</span></div>
        </div>
    ''', unsafe_allow_html=True)

    # ─── SIDEBAR BOTTOM SECTION ──────────────────────────────────
    with st.sidebar:
        st.markdown("---")
        if is_logged_in:
            user = st.session_state.get("user") or {}
            
            # Force get custom photo if it exists in the backend profile
            profile = fetch_user_profile(user_id)
            if profile:
                resume_data = profile.get("resume_data") or {}
                personal_info = resume_data.get("personal_info") or {}
                custom_photo = personal_info.get("custom_photo")
                if custom_photo:
                    user["photo_url"] = custom_photo

            photo_url = (user.get("photo_url") or "").strip()
            if photo_url and photo_url.startswith("/"):
                photo_url = f"{API_URL}{photo_url}"
            avatar_url = photo_url or f"https://api.dicebear.com/7.x/avataaars/svg?seed={user_id}&backgroundColor=b6e3f4"

            # Render a small profile section with 28x28 avatar at sidebar bottom
            display_name = (user.get("name") or "").strip() or (user.get("email") or "").strip() or user_id
            if len(display_name) > 18:
                display_name = display_name[:18] + "…"
            st.markdown(f'''
                <div class="bottom-profile-btn">
                    <img id="sidebar-avatar" class="sidebar-tab-avatar" 
                         src="{avatar_url}" alt="Profile"
                         onerror="this.onerror=null; this.src='https://api.dicebear.com/7.x/initials/svg?seed={user_id}&backgroundColor=b6e3f4';" />
                    <span style="color:rgba(255,255,255,0.9); font-size:13px; font-weight:500;">{display_name}</span>
                </div>
            ''', unsafe_allow_html=True)
            
            col_profile, col_logout = st.columns(2)
            with col_profile:
                if st.button("My Profile", use_container_width=True, key="sb_profile_btn"):
                    st.switch_page("pages/3_Profile.py")
            with col_logout:
                if st.button("Logout", use_container_width=True, key="sb_logout_btn"):
                    clear_user_session()
                    st.rerun()
        else:
            if st.button("Login / Register", use_container_width=True, key="sb_login_btn"):
                login_modal()

def track_action(action, item_title, job_data=None):
    try:
        user_id = st.session_state.get("user_id", "default")
        payload = {
            "user_id": user_id,
            "action": action,
            "item": item_title
        }
        if job_data:
            payload["job_data"] = job_data
            
        requests.post("http://127.0.0.1:8000/user/action", json=payload, timeout=2)
        
        # Invalidate saved jobs cache if user toggled a save
        if action in ("save", "unsave"):
            st.session_state.pop("_cached_saved_jobs", None)
    except Exception as e:
        pass # Silently fail if backend tracking is slow/down

def load_saved_state():
    if "saved_jobs_initialized" not in st.session_state:
        try:
            user_id = st.session_state.get("user_id", "default")
            saved_jobs = fetch_saved_jobs_cached(user_id)
            for job in saved_jobs:
                title = job.get("job")
                if title:
                    st.session_state[f"saved_{title}"] = True
            st.session_state["saved_jobs_initialized"] = True
        except Exception:
            pass

@st.dialog("Skill Gap Analysis", width="large")
def show_skill_gap_dialog(job_title, job_desc):
    user_id = st.session_state.get("user_id", "default")
    if user_id == "default":
        st.warning("Please login to use the Skill Gap Analyzer.")
        return
        
    with st.spinner("Analyzing skill gap..."):
        try:
            resp = requests.post(
                "http://127.0.0.1:8000/api/analyze-skill-gap", 
                json={"user_id": user_id, "job_description": job_desc, "job_title": job_title},
                timeout=10
            )
            data = resp.json()
            if resp.ok:
                pct = data.get("match_percentage", 0)
                
                st.markdown(f"### Match: {pct}%")
                st.progress(pct / 100.0)
                
                st.markdown("#### ✅ Matched Skills")
                matched_html = "".join([f'<span class="skill-matched">{s}</span>' for s in data.get("matched_skills", [])])
                st.markdown(f"<div>{matched_html}</div>" if matched_html else "<p>No matched skills found.</p>", unsafe_allow_html=True)
                
                st.markdown("---")
                st.markdown("#### ❌ Missing Skills")
                missing_html = "".join([f'<span class="skill-missing">{s}</span>' for s in data.get("missing_skills", [])])
                st.markdown(f"<div>{missing_html}</div>" if missing_html else "<p>You have all the required skills!</p>", unsafe_allow_html=True)
                
                recs = data.get("recommendations", [])
                if recs:
                    st.markdown("---")
                    st.markdown("#### 📚 Recommended Learning")
                    for r in recs:
                        st.markdown(f"- **{r['skill']}**: [Find courses on {r['platform']}]({r['url']})")
            else:
                st.error(data.get("detail", "Error analyzing skill gap."))
        except Exception as e:
            st.error(f"Connection error: {e}")

def render_job_cards(results):
    load_saved_state()
    for i in range(0, len(results), 2):
        cols = st.columns(2)
        for j in range(2):
            if i + j >= len(results): break
            job = results[i + j]
            col = cols[j]
            
            # Use columns as cards using standard st container
            with col:
                title_text = (job.get("job") or "Job Title N/A")[:80]
                company    = (job.get("company_name") or job.get("company") or "N/A")[:60]
                location   = (job.get("location") or "N/A")[:50]
                score      = job.get("similarity_score", 0)
                tags       = job.get("tags") or ""
                desc       = job.get("job_details") or job.get("Job Description") or ""
                url        = job.get("url") or ""
                match_pct  = job.get("_match_pct")
                if match_pct is None:
                    try:
                        s = float(score or 0)
                        match_pct = int(round(s * 100)) if 0 <= s <= 1 else int(round(min(100.0, s)))
                    except Exception:
                        match_pct = 0
                if match_pct >= 80:
                    match_color = "#2ecc71"
                elif match_pct >= 50:
                    match_color = "#f1c40f"
                else:
                    match_color = "#e74c3c"

                desc = re.sub(r'\n{3,}', '\n\n', desc).strip()
                desc_html = desc.replace("\n", "<br>")

                snap = tags[:120] + ("…" if len(tags) > 120 else "") if tags else ""
                snap_block = f'<div class="job-snapshot">💡 <strong>Snapshot:</strong> {snap}</div>' if snap else ""
                
                # Render visual part of the card
                card_html = f"""
                <div class="job-card" style="height: 420px; margin-bottom: 0;">
                  <p class="job-title">{title_text}</p>
                  <div class="job-meta">🏢 <strong style="color:#ffffff">{company}</strong> &nbsp;|&nbsp; 📍 {location}</div>
                  <div class="job-score">🔥 Match: <span style="color:{match_color}; font-weight:800;">{match_pct}%</span></div>
                  {snap_block}
                  <div class="job-desc">
                    <strong style="color:rgba(255,255,255,.5);font-size:11px;text-transform:uppercase;letter-spacing:.5px;">Description</strong><br><br>
                    {desc_html}
                  </div>
                </div>"""
                st.markdown(card_html, unsafe_allow_html=True)
                
                # Render interactive Streamlit widgets underneath the card visual for tracking
                b1, b2, b3 = st.columns([1, 1, 1])
                with b1:
                    resolved_url = url
                    if not resolved_url:
                        li_query = urllib.parse.quote(title_text)
                        li_company = urllib.parse.quote(company)
                        resolved_url = f"https://www.linkedin.com/jobs/search/?keywords={li_query}&company={li_company}"
                    
                    st.link_button("👉 Apply", resolved_url, use_container_width=True)
                            
                with b2:
                    save_key = f"saved_{title_text}"
                    is_saved = st.session_state.get(save_key, False)
                    
                    if is_saved:
                        if st.button("❌ Unsave", key=f"unsave_btn_{i}_{j}_{title_text[:10]}", use_container_width=True):
                            track_action("unsave", title_text)
                            st.session_state[save_key] = False
                            st.rerun()
                    else:
                        if st.button("⭐ Save", key=f"save_btn_{i}_{j}_{title_text[:10]}", use_container_width=True):
                            track_action("save", title_text, job_data=job)
                            st.session_state[save_key] = True
                            st.rerun()
                            
                with b3:
                    if st.button("📊 Gap", key=f"gap_btn_{i}_{j}_{title_text[:10]}", use_container_width=True):
                        show_skill_gap_dialog(title_text, desc)
                
                st.markdown("<div style='margin-bottom: 16px;'></div>", unsafe_allow_html=True)

def render_resume_charts(score, breakdown):
    """Renders a Gauge and Line chart for the resume score using Chart.js."""
    import json
    color = "#10b981" if score >= 75 else "#ef4444"
    
    # Prepare data for Line Chart
    labels = list(breakdown.keys())
    values = list(breakdown.values())
    
    html_code = f"""
    <style>
        body {{ background-color: transparent !important; margin: 0; overflow: hidden; color-scheme: dark; }}
    </style>
    <div id="resume-charts-container" style="display: flex; justify-content: space-between; align-items: center; gap: 20px; font-family: 'Inter', sans-serif; color: white; margin: 20px 0; opacity: 0; animation: fadeIn 0.4s 0.1s forwards;">
        <style>@keyframes fadeIn {{ to {{ opacity: 1; }} }}</style>
        <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
        
        <!-- Left: Gauge/Circular Chart -->
        <div style="flex: 1; text-align: center; position: relative;">
            <canvas id="gaugeChart" style="max-height: 180px;"></canvas>
            <div style="position: absolute; bottom: 15%; left: 50%; transform: translateX(-50%); font-size: 28px; font-weight: 800; color: {color};">{score}%</div>
        </div>

        <!-- Center: Big Score -->
        <div style="flex: 1; text-align: center; background: rgba(255,255,255,0.05); padding: 25px 20px; border-radius: 20px; border: 1px solid rgba(255,255,255,0.1); backdrop-filter: blur(10px);">
            <div style="font-size: 13px; color: rgba(255,255,255,0.5); font-weight: 700; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 5px;">ATS Match Score</div>
            <div style="font-size: 68px; font-weight: 900; color: {color}; line-height: 1; margin: 5px 0 10px 0;">{score}</div>
            <div style="font-size: 14px; font-weight: 800; color: {color}; background: {color}15; padding: 4px 12px; border-radius: 99px; display: inline-block;">
                {"PRIME PROFILE" if score >= 75 else "OPTIMIZATION RECOMMENDED"}
            </div>
        </div>

        <!-- Right: Line Chart Breakdown -->
        <div style="flex: 1.5; text-align: center;">
            <canvas id="lineChart" style="max-height: 180px;"></canvas>
        </div>

    </div>

    <script>
        // 1. Gauge Chart (Doughnut)
        const ctxGauge = document.getElementById('gaugeChart').getContext('2d');
        new Chart(ctxGauge, {{
            type: 'doughnut',
            data: {{
                datasets: [{{
                    data: [{score}, {100-score}],
                    backgroundColor: ['{color}', 'rgba(255,255,255,0.1)'],
                    borderWidth: 0,
                    circumference: 180,
                    rotation: 270,
                    cutout: '80%'
                }}]
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {{ legend: {{ display: false }}, tooltip: {{ enabled: false }} }}
            }}
        }});

        // 2. Line Chart
        const ctxLine = document.getElementById('lineChart').getContext('2d');
        new Chart(ctxLine, {{
            type: 'line',
            data: {{
                labels: {json.dumps(labels)},
                datasets: [{{
                    label: 'Breakdown',
                    data: {json.dumps(values)},
                    borderColor: '{color}',
                    backgroundColor: 'rgba({0 if score < 75 else 16}, {0 if score < 75 else 185}, {0 if score < 75 else 129}, 0.2)',
                    fill: true,
                    tension: 0.4,
                    pointBackgroundColor: '{color}',
                    pointRadius: 4,
                    borderWidth: 3
                }}]
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {{ legend: {{ display: false }} }},
                layout: {{
                    padding: {{ left: 10, right: 25, bottom: 5, top: 10 }}
                }},
                scales: {{
                    y: {{ beginAtZero: true, max: 30, display: false }},
                    x: {{ 
                        grid: {{ display: false }}, 
                        ticks: {{ color: 'rgba(255,255,255,0.5)', font: {{ size: 10, weight: '600' }} }} 
                    }}
                }}
            }}
        }});
    </script>
    """
    st.components.v1.html(html_code, height=240)

def render_remove_resume_button():
    """Renders a standardized 'Remove Resume' button that clears relevant session state and backend DB."""
    if st.button("🗑️ Remove & Reset Resume", key="global_remove_resume_btn", help="Clear current resume and upload/analyze a new one"):
        st.session_state.pop("_upload_resume_result", None)
        st.session_state.pop("_upload_resume_fp", None)
        st.session_state.pop("_upload_resume_name", None)
        st.session_state.pop("_last_resume_fp", None)
        
        user_id = st.session_state.get("user_id", "default")
        if user_id != "default":
            API_URL = "http://127.0.0.1:8000"
            try:
                requests.post(
                    f"{API_URL}/user/profile/update", 
                    json={"user_id": user_id, "clear_resume": True},
                    timeout=5
                )
                fetch_user_profile(user_id, force=True)
            except Exception:
                pass
                
        st.success("Resume data cleared! Refreshing...")
        st.rerun()
