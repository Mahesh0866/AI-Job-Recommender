import streamlit as st
import requests
import json
from utils import load_css, render_job_cards, render_login_button, render_resume_charts, render_remove_resume_button, fetch_user_profile

st.set_page_config(page_title="Upload Resume | AI Job Recommender", layout="wide", initial_sidebar_state="expanded")
load_css()
render_login_button()

API_URL = "http://127.0.0.1:8000"
user_id = st.session_state.get("user_id", "default")

st.markdown('<h1 class="app-title">Resume to Jobs <span>Matcher</span></h1>', unsafe_allow_html=True)
st.markdown('<p class="app-subtitle">Upload your resume to get AI-powered job matches instantly.</p>', unsafe_allow_html=True)

# (Removed local render_resume_charts as it's now in utils.py)

# ── Resume Data Handling ────────────────────────────────────────────────────
cached = st.session_state.get("_upload_resume_result")

# Auto-hydrate from DB if no session cache but user has resume
if not cached and user_id != "default":
    try:
        data = fetch_user_profile(user_id)
        if data:
            resume_data = data.get("resume_data")
            if resume_data and "resume_score" in resume_data:
                cached = {
                    "profile": resume_data,
                    "matched_jobs": resume_data.get("matched_jobs", [])
                }
                st.session_state["_upload_resume_result"] = cached
                st.session_state["_upload_resume_name"] = "Saved Resume"
    except Exception:
        pass

# ── Header / Top Bar for Actions ───────────────────────────────────────────
col_title, col_action = st.columns([4, 1])

with col_action:
    if cached:
        render_remove_resume_button()

# ── Main Content ────────────────────────────────────────────────────────────
if not cached:
    # State: No Resume Uploaded
    uploaded_file = st.file_uploader(
        "📄 Upload your resume",
        type=["pdf", "docx", "doc"],
        help="Max file size: 10 MB. Supported formats: PDF, DOCX",
        key="upload_resume_widget"
    )

    if uploaded_file is not None:
        file_fp = f"{uploaded_file.name}_{uploaded_file.size}"
        last_fp = st.session_state.get("_upload_resume_fp", "")

        if file_fp != last_fp:
            st.session_state["_upload_resume_fp"] = file_fp
            st.session_state.pop("_upload_resume_result", None)

            file_size_mb = len(uploaded_file.getvalue()) / (1024 * 1024)
            st.info(f"📎 **{uploaded_file.name}** ({file_size_mb:.1f} MB) — Analyzing…")

            with st.spinner("🔍 Analyzing your resume with AI…"):
                try:
                    files   = {"file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type)}
                    payload = {"user_id": user_id}
                    resp    = requests.post(f"{API_URL}/upload-resume", files=files, data=payload, timeout=120)

                    if resp.ok:
                        result = resp.json()
                        st.session_state["_upload_resume_result"] = result
                        st.session_state["_upload_resume_name"]   = uploaded_file.name
                        if user_id != "default":
                            fetch_user_profile(user_id, force=True)
                        st.success("✅ Resume analyzed successfully!")
                        import time; time.sleep(0.6)
                        st.rerun()
                    else:
                        st.error(f"❌ {resp.json().get('detail', 'Upload failed.')}")
                        st.session_state["_upload_resume_fp"] = ""

                except Exception as e:
                    st.error(f"❌ Error: {e}")
                    st.session_state["_upload_resume_fp"] = ""

    # Nothing uploaded → show placeholder
    if not uploaded_file:
        st.markdown("""
        <div class="upload-zone">
        <div style="font-size:56px;margin-bottom:20px;">📄</div>
        <h3 style="color:#f9fafb;margin:0 0 10px 0;font-weight:700;">Drop your resume here</h3>
        <p style="color:#9ca3af;font-size:14px;margin:0;">Supports <strong>PDF</strong> and <strong>DOCX</strong> files up to 10 MB</p>
        </div>
        """, unsafe_allow_html=True)

else:
    # State: Resume Uploaded → Show Charts & Profiles
    profile      = cached.get("profile", {})
    matched_jobs = cached.get("matched_jobs", [])
    score        = profile.get("resume_score", 0)
    breakdown    = profile.get("score_breakdown", {})
    fname        = st.session_state.get("_upload_resume_name", "Resume")

    st.markdown("---")
    
    # ── Centered Charts & Score ──────────────────────────────────────────
    render_resume_charts(score, breakdown)
    
    st.markdown(f"""
    <div style="text-align:center; margin-top:-10px; margin-bottom:30px;">
        <span style="font-size:14px; color:rgba(255,255,255,0.4); font-weight:500;">FILE: </span>
        <span style="font-size:14px; color:rgba(255,255,255,0.8); font-weight:700;">{fname}</span>
    </div>
    """, unsafe_allow_html=True)

    # ── Extracted profile ──────────────────────────────────────────────────
    st.markdown('<div class="section-heading">📋 Extracted Profile</div>', unsafe_allow_html=True)
    st.markdown('<div class="profile-container">', unsafe_allow_html=True)

    personal = profile.get("personal_info", {})
    if personal:
        label_map = {
            "name": ("👤", "Name"), "email": ("📧", "Email"),
            "phone": ("📱", "Phone"), "address": ("📍", "Address"),
            "linkedin": ("🔗", "LinkedIn"), "github": ("💻", "GitHub"),
            "date_of_birth": ("🎂", "DOB"), "gender": ("⚧", "Gender")
        }
        rows = ""
        for key in ["name", "email", "phone", "address", "linkedin", "github", "date_of_birth", "gender"]:
            val = personal.get(key)
            if val:
                icon, label = label_map[key]
                rows += f'<div class="info-row"><span class="info-label">{icon} {label}</span><span class="info-value">{val}</span></div>'
        if rows:
            st.markdown(f'<div class="profile-section"><h3>👤 Personal Details</h3>{rows}</div>', unsafe_allow_html=True)

    # ... remaining profile rendering sections (Skills, Roles, Experience, Education) ...
    # (Keeping these from original but condensed for brevity in write_to_file)
    # I'll include them to ensure completeness.
    
    roles = profile.get("job_roles", [])
    if roles:
        roles_html = "".join(f'<span class="role-tag">{r}</span>' for r in roles)
        st.markdown(f'<div class="profile-section"><h3>🎯 Target Job Roles</h3>{roles_html}</div>', unsafe_allow_html=True)

    skills = profile.get("skills", [])
    if skills:
        skills_html = "".join(f'<span class="skill-tag">{s}</span>' for s in skills)
        st.markdown(f'<div class="profile-section"><h3>🛠️ Skills Detected ({len(skills)})</h3>{skills_html}</div>', unsafe_allow_html=True)

    experience = profile.get("experience", [])
    if experience:
        exp_items = ""
        for exp in experience:
            title, company, duration = exp.get("title", "N/A"), exp.get("company", ""), exp.get("duration", "")
            comp = f" at <strong>{company}</strong>" if company else ""
            dur  = f'<div class="exp-duration">📅 {duration}</div>' if duration else ""
            exp_items += f'<div class="exp-item"><strong>{title}</strong>{comp}{dur}</div>'
        st.markdown(f'<div class="profile-section"><h3>💼 Experience</h3>{exp_items}</div>', unsafe_allow_html=True)

    education = profile.get("education", [])
    if education:
        edu_items = "".join([f'<div class="edu-item"><strong>{edu.get("degree", "N/A")}</strong>' + (f'<div class="edu-year">🎓 {edu.get("year")}</div>' if edu.get("year") else "") + '</div>' for edu in education])
        st.markdown(f'<div class="profile-section"><h3>🎓 Education</h3>{edu_items}</div>', unsafe_allow_html=True)

    st.markdown('</div>', unsafe_allow_html=True)

    # ── Job Recommendations ────────────────────────────────────────────────
    st.markdown("---")
    if matched_jobs:
        st.markdown(f'<div class="section-heading">🎯 Top {len(matched_jobs)} Job Matches For You</div>', unsafe_allow_html=True)
        
        # Filters
        st.markdown("#### Filter Opportunities")
        f_col1, f_col2, f_col3 = st.columns(3)
        with f_col1:
            filter_company = st.text_input("🏢 Company Name")
        with f_col2:
            filter_city = st.text_input("📍 City/Location")
        with f_col3:
            filter_score = st.slider("🔥 Min Match Score", 0.0, 1.0, 0.0, 0.01)
            
        filtered_jobs = []
        for j in matched_jobs:
            c = (j.get("company_name") or j.get("company") or "").lower()
            l = (j.get("location") or "").lower()
            sc = float(j.get("similarity_score", 0))
            
            if filter_company.lower() not in c:
                continue
            if filter_city.lower() not in l:
                continue
            if sc < filter_score:
                continue
                
            filtered_jobs.append(j)

        st.write("")
        if filtered_jobs:
            render_job_cards(filtered_jobs)
        else:
            st.info("No jobs match the current filters.")
    else:
        st.warning("⚠️ No matching jobs found. Try a more detailed resume.")
