import streamlit as st
import requests
from utils import load_css, render_login_button, render_resume_charts, render_remove_resume_button, fetch_user_profile

st.set_page_config(page_title="Profile | AI Job Recommender", layout="wide", initial_sidebar_state="expanded")
load_css()
render_login_button()

API_URL = "http://127.0.0.1:8000"

st.markdown('<h1 class="app-title">My <span>Profile</span></h1>', unsafe_allow_html=True)
st.markdown('<p class="app-subtitle">Your personal information and career details.</p>', unsafe_allow_html=True)

user_id = st.session_state.get("user_id", "default")

if user_id == "default":
    st.warning("Please login to view your profile.")
    st.stop()

# ── Fetch profile data ───────────────────────────────────────────
resume_data = None
with st.spinner("Loading profile..."):
    data = fetch_user_profile(user_id)
    if data:
        resume_data = data.get("resume_data")
    else:
        st.error("Could not fetch profile data.")

# ── Build personal info from whatever is available ────────────────
personal = {}
if resume_data and resume_data.get("personal_info"):
    personal = resume_data["personal_info"]

# Fill in from Google OAuth session data if fields are empty
google_name = st.session_state.get("google_name", "")
google_pic = st.session_state.get("google_picture", "")
if not personal.get("name") and google_name:
    personal["name"] = google_name
if not personal.get("email") and user_id != "default":
    personal["email"] = user_id
if not google_pic and personal.get("google_picture"):
    google_pic = personal["google_picture"]

# ── Profile Photo + Editable Form (ALWAYS shown) ─────────────────
col1, col2 = st.columns([3, 7]) # Use full width better, give more space to form

with col1:
    # ── Custom HTML/JS UI for Profile Photo ────────────────────
    import streamlit.components.v1 as components
    import os
    
    # Read the HTML template
    current_dir = os.path.dirname(os.path.abspath(__file__))
    frontend_dir = os.path.dirname(current_dir)
    html_path = os.path.join(frontend_dir, "components", "profile_photo_ui.html")
    
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            html_content = f.read()
            
        # Determine defaults
        custom_photo = personal.get("custom_photo", "")
        gender = st.session_state.get("gender", "")
        if not gender and personal.get("gender"):
            gender = personal["gender"].lower()
            
        default_avatar = ""
        if gender == "male":
             default_avatar = f"https://avatar.iran.liara.run/public/boy?username={user_id}"
        elif gender == "female":
             default_avatar = f"https://avatar.iran.liara.run/public/girl?username={user_id}"
        else:
             default_avatar = f"https://api.dicebear.com/7.x/avataaars/svg?seed={user_id}&backgroundColor=b6e3f4"
             
        if google_pic and not custom_photo:
            default_avatar = google_pic
            
        # Inject dynamic variables
        html_content = html_content.replace("{{ USER_ID }}", user_id)
        html_content = html_content.replace("{{ API_URL }}", API_URL)
        html_content = html_content.replace("{{ CURRENT_GENDER }}", gender)
        html_content = html_content.replace("{{ CUSTOM_PHOTO }}", custom_photo)
        html_content = html_content.replace("{{ DEFAULT_AVATAR_URL }}", default_avatar)
        
        # Render the component
        components.html(html_content, height=480, scrolling=False)
    else:
        st.error("Profile UI template not found.")

with col2:
    st.markdown("### Personal Details")

    with st.form("edit_profile_form"):
        e_name = st.text_input("Full Name", value=personal.get("name", ""))
        e_email = st.text_input("Email Address", value=personal.get("email", ""))
        e_phone = st.text_input("Phone Number", value=personal.get("phone", ""))
        
        # Gender Selection
        gender_options = ["", "Male", "Female", "Other"]
        current_gender = personal.get("gender", "").capitalize()
        if current_gender not in gender_options:
            current_gender = ""
        e_gender = st.selectbox("Gender", gender_options, index=gender_options.index(current_gender) if current_gender in gender_options else 0)
        
        e_address = st.text_input("Address", value=personal.get("address", ""))

        col3, col4 = st.columns(2)
        e_linkedin = col3.text_input("LinkedIn", value=personal.get("linkedin", ""))
        e_github = col4.text_input("GitHub", value=personal.get("github", ""))

        submitted = st.form_submit_button("Save Profile Changes", type="primary")
        if submitted:
            # Start with existing personal info so we don't overwrite custom_photo or google_picture
            updated_personal_info = dict(personal)
            updated_personal_info.update({
                "name": e_name,
                "email": e_email,
                "phone": e_phone,
                "gender": e_gender,
                "address": e_address,
                "linkedin": e_linkedin,
                "github": e_github
            })
            
            try:
                resp = requests.post(
                    f"{API_URL}/user/profile/update", 
                    json={"user_id": user_id, "personal_info": updated_personal_info},
                    timeout=5
                )
                if resp.ok:
                    st.session_state.gender = e_gender.lower()
                    fetch_user_profile(user_id, force=True)
                    st.success("Profile changes saved successfully!")
                    st.rerun()
                else:
                    st.error("Failed to update profile.")
            except Exception as e:
                st.error(f"Error saving profile: {e}")

# ── Resume Section (Conditional UI) ─────────────────────────────────
st.markdown("<div style='margin-top:40px;'></div>", unsafe_allow_html=True)
st.markdown("<h2>📄 Resume & Match Profile</h2>", unsafe_allow_html=True)

cached = st.session_state.get("_upload_resume_result")
active_profile = cached.get("profile", {}) if cached else resume_data
fname = st.session_state.get("_upload_resume_name", "Resume File") if cached else "Saved Resume"

if active_profile:
    # State: Resume Uploaded → Show Charts & Remove Button
    col_title, col_empty, col_action = st.columns([7, 1.5, 1.5])
    with col_action:
        if st.button("🗑️ Remove Resume", key="remove_resume_profile_btn", help="Delete this resume and upload a new one", use_container_width=True):
            # Clear session state
            st.session_state.pop("_upload_resume_result", None)
            st.session_state.pop("_upload_resume_fp", None)
            st.session_state.pop("_upload_resume_name", None)
            st.session_state.pop("_last_resume_fp", None)
            
            # IMPORTANT: clear it from the backend DB so it doesn't reload
            try:
                requests.post(
                    f"{API_URL}/user/profile/update", 
                    json={"user_id": user_id, "clear_resume": True},
                    timeout=5
                )
                fetch_user_profile(user_id, force=True)
            except Exception:
                pass
            
            st.success("Resume removed!")
            st.rerun()

    score = active_profile.get("resume_score", 0)
    breakdown = active_profile.get("score_breakdown", {})
    
    # Fallback if the saved resume in DB is from before we added score_breakdown
    if not breakdown:
        breakdown = {"Contact Info": 0, "Experience": 0, "Education": 0, "Skills": 0, "Formatting": 0}

    st.markdown("---")
    render_resume_charts(score, breakdown)
    st.markdown(f"""
    <div style="text-align:center; margin-top:-10px; margin-bottom:30px;">
        <span style="font-size:14px; color:rgba(255,255,255,0.4); font-weight:500;">FILE: </span>
        <span style="font-size:14px; color:rgba(255,255,255,0.8); font-weight:700;">{fname}</span>
    </div>
    """, unsafe_allow_html=True)

    col_left, col_right = st.columns(2)

    with col_left:
        roles = active_profile.get("job_roles", [])
        if roles:
            roles_html = "".join(f'<span class="role-tag">{r}</span>' for r in roles)
            st.markdown(f'<div class="profile-section"><h3>Target Job Roles</h3>{roles_html}</div>', unsafe_allow_html=True)

        skills = active_profile.get("skills", [])
        if skills:
            skills_html = "".join(f'<span class="skill-tag">{s}</span>' for s in skills)
            st.markdown(f'<div class="profile-section"><h3>Skills ({len(skills)})</h3>{skills_html}</div>', unsafe_allow_html=True)

    with col_right:
        experience = active_profile.get("experience", [])
        if experience:
            exp_items = ""
            for exp in experience:
                title, company, duration = exp.get("title", "N/A"), exp.get("company", ""), exp.get("duration", "")
                comp = f" at <strong>{company}</strong>" if company else ""
                dur = f'<div class="exp-duration">{duration}</div>' if duration else ""
                exp_items += f'<div class="exp-item"><strong>{title}</strong>{comp}{dur}</div>'
            st.markdown(f'<div class="profile-section"><h3>Experience</h3>{exp_items}</div>', unsafe_allow_html=True)

        education = active_profile.get("education", [])
        if education:
            edu_items = "".join([f'<div class="edu-item"><strong>{edu.get("degree", "N/A")}</strong>' + (f'<div class="edu-year">{edu.get("year")}</div>' if edu.get("year") else "") + '</div>' for edu in education])
            st.markdown(f'<div class="profile-section"><h3>Education</h3>{edu_items}</div>', unsafe_allow_html=True)

else:
    # State: No Resume Uploaded
    st.markdown("<p style='color:#a0a0a0;'>Upload your resume to instantly extract skills and match jobs.</p>", unsafe_allow_html=True)
    resume_file = st.file_uploader(
        "📄 Upload Resume", type=["pdf", "docx", "doc"],
        key="profile_resume_upload",
        help="Upload to auto-fill skills, experience & education"
    )

    if resume_file is not None:
        file_fp = f"{resume_file.name}_{resume_file.size}"
        last_fp = st.session_state.get("_last_resume_fp", "")

        if file_fp != last_fp:
            st.session_state["_last_resume_fp"] = file_fp
            with st.spinner("🔍 Analyzing resume…"):
                try:
                    files = {"file": (resume_file.name, resume_file.getvalue(), resume_file.type)}
                    resp = requests.post(
                        f"{API_URL}/upload-resume",
                        files=files, data={"user_id": user_id},
                        timeout=120
                    )
                    if resp.ok:
                        st.session_state["_upload_resume_result"] = resp.json()
                        st.session_state["_upload_resume_name"] = resume_file.name
                        st.session_state["_upload_resume_fp"] = ""
                        fetch_user_profile(user_id, force=True)
                        
                        st.success("✅ Resume analyzed and saved! Refreshing…")
                        import time; time.sleep(1.2)
                        st.rerun()
                    else:
                        st.error(f"❌ {resp.json().get('detail', 'Upload failed.')}")
                        st.session_state["_last_resume_fp"] = ""
                except Exception as exc:
                    st.error(f"❌ Error: {exc}")
                    st.session_state["_last_resume_fp"] = ""

# ── Logout at the very bottom ────────────────────────────────────
st.markdown("<br><br>", unsafe_allow_html=True)
if st.button("Log Out of Application", use_container_width=True, type="secondary"):
    from utils import clear_user_session
    clear_user_session()
    st.query_params.clear()
    st.switch_page("Search_Jobs.py")
