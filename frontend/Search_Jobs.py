import streamlit as st
import requests
from utils import load_css, render_job_cards, render_login_button, login_modal, fetch_saved_jobs_cached, bootstrap_auth
from st_keyup import st_keyup
st.set_page_config(page_title="Search Jobs | AI Job Recommender", layout="wide", initial_sidebar_state="expanded")
load_css()
bootstrap_auth()
render_login_button()

API_URL = "http://127.0.0.1:8000"

if "view_mode" not in st.session_state:
    st.session_state.view_mode = "🔍 Search"

col1, col2 = st.columns([4, 1])

with col1:
    st.markdown('<h1 class="app-title">AI Job <span>Search</span></h1>', unsafe_allow_html=True)
    st.markdown('<p class="app-subtitle">Search for jobs directly using keywords and skills.</p>', unsafe_allow_html=True)

with col2:
    st.write("")
    st.write("")
    if st.session_state.view_mode == "🔍 Search":
        if st.button("⭐ Saved Jobs", use_container_width=True):
            st.session_state.view_mode = "⭐ Saved Jobs"
            st.rerun()
    else:
        if st.button("🔙 Back to Search", use_container_width=True):
            st.session_state.view_mode = "🔍 Search"
            st.rerun()

if st.session_state.view_mode == "🔍 Search":
    query = st_keyup(
        "Search",
        placeholder="Type e.g. 'Python Developer', 'Data Analyst'…",
        label_visibility="collapsed",
        debounce=100
    )
    # Toggle search bar "active" styling once user starts typing
    if query:
        st.session_state["_search_active"] = True

    # ── Filters (instant apply) ─────────────────────────────────────────
    # Default: collapsed (closed). Sits below the search bar.
    with st.expander("Filters", expanded=False):
        f_col1, f_col2, f_col3 = st.columns(3)
        with f_col1:
            f_location = st.text_input("City / Location", key="f_location")
            f_company = st.text_input("Company Name", key="f_company")
        with f_col2:
            f_job_type = st.selectbox("Job Type", ["", "Full Time", "Part Time", "Remote", "Internship"], key="f_job_type")
            f_exp = st.selectbox("Experience Level", ["", "Fresher", "Mid", "Senior"], key="f_exp")
        with f_col3:
            f_min_match = st.slider("Minimum Match %", 0, 100, 0, key="f_min_match")
            smin, smax = st.columns(2)
            with smin:
                f_salary_min = st.number_input("Salary Min", min_value=0, value=0, step=1000, key="f_salary_min")
            with smax:
                f_salary_max = st.number_input("Salary Max", min_value=0, value=0, step=1000, key="f_salary_max")

        if st.button("Clear All Filters", use_container_width=True):
            for k in ["f_location","f_company","f_job_type","f_exp","f_min_match","f_salary_min","f_salary_max"]:
                if k in st.session_state:
                    del st.session_state[k]
            st.rerun()
    
    # Track unique anonymous searches
    if "anon_searches" not in st.session_state:
        st.session_state.anon_searches = set()
        
    user_id = st.session_state.get("user_id", "default")
    
    if user_id == "default" and query and query not in st.session_state.anon_searches and len(st.session_state.anon_searches) >= 2:
        st.warning("⚠️ **Search Limit Reached!** You've used your 2 free searches. Please login or register to continue finding jobs.")
        login_modal()
    elif query:
        # If it's a new query and under the limit (or they are logged in), track it if anonymous
        if user_id == "default" and query not in st.session_state.anon_searches:
            st.session_state.anon_searches.add(query)
            
        with st.spinner("Searching…"):
            try:
                resp = requests.post(f"{API_URL}/recommend", json={"query": query, "top_k": 30}, timeout=20)
                if resp.ok:
                    results = resp.json().get("results", [])
                    
                    # Track the search action
                    try:
                        requests.post(f"{API_URL}/user/action", json={
                            "user_id": user_id,
                            "action": "search",
                            "item": query
                        }, timeout=2)
                    except Exception:
                        pass
                else:
                    results = []
                    st.error("Backend error.")
            except Exception as e:
                results = []
                st.error(f"Connection error: {e}")

        if results:
            st.success(f"✅ **{len(results)}** recommendations for **'{query}'**")
            st.write("")
            # Apply filters locally (instant on change)
            def _job_match_pct(job: dict) -> int:
                score = job.get("similarity_score", 0) or 0
                try:
                    score = float(score)
                except Exception:
                    score = 0.0
                if 0 <= score <= 1:
                    return int(round(score * 100))
                return int(round(min(100.0, score)))

            def _contains(hay: str, needle: str) -> bool:
                return needle.lower() in (hay or "").lower()

            filtered = []
            for job in results:
                loc = job.get("location") or ""
                comp = job.get("company_name") or job.get("company") or ""
                jt = (job.get("work_type") or "").lower()
                desc = (job.get("job_details") or "").lower()
                match_pct = _job_match_pct(job)

                if f_location and not _contains(loc, f_location):
                    continue
                if f_company and not _contains(comp, f_company):
                    continue
                if f_job_type:
                    want = f_job_type.lower()
                    if want == "full time" and "full" not in jt:
                        continue
                    if want == "part time" and "part" not in jt:
                        continue
                    if want == "remote" and "remote" not in jt and "remote" not in desc:
                        continue
                    if want == "internship" and "intern" not in jt and "intern" not in desc:
                        continue
                if f_exp:
                    want = f_exp.lower()
                    # naive keyword detection
                    if want == "fresher" and not any(x in desc for x in ["fresher","entry","junior","0-1","0 to 1"]):
                        continue
                    if want == "mid" and not any(x in desc for x in ["mid","2-4","2 to 4","3+","3 years"]):
                        continue
                    if want == "senior" and not any(x in desc for x in ["senior","lead","5+","5 years","7+"]):
                        continue
                if match_pct < f_min_match:
                    continue

                # salary filter best-effort (if salary exists)
                salary = job.get("salary") or job.get("salary_min") or 0
                try:
                    salary = float(salary) if salary else 0.0
                except Exception:
                    salary = 0.0
                if f_salary_min and salary and salary < f_salary_min:
                    continue
                if f_salary_max and salary and salary > f_salary_max:
                    continue

                job["_match_pct"] = match_pct
                filtered.append(job)

            # Show active filter chips (simple)
            chips = []
            if f_location: chips.append(f"📍 {f_location}")
            if f_company: chips.append(f"🏢 {f_company}")
            if f_job_type: chips.append(f"🧩 {f_job_type}")
            if f_exp: chips.append(f"🎯 {f_exp}")
            if f_min_match: chips.append(f"✅ {f_min_match}%+")
            if f_salary_min: chips.append(f"💰 min {int(f_salary_min)}")
            if f_salary_max: chips.append(f"💰 max {int(f_salary_max)}")
            if chips:
                st.markdown(" ".join([f"`{c}`" for c in chips]))

            render_job_cards(filtered)
        elif query:
            st.warning("No recommendations found. Try different keywords.")

elif st.session_state.view_mode == "⭐ Saved Jobs":
    st.markdown("### My Saved Jobs")
    with st.spinner("Loading saved jobs..."):
        try:
            user_id = st.session_state.get("user_id", "default")
            saved_results = fetch_saved_jobs_cached(user_id)
            
            if saved_results:
                st.success(f"You have **{len(saved_results)}** saved jobs.")
                st.write("")
                render_job_cards(saved_results)
            else:
                st.info("You haven't saved any jobs yet. Start searching and save jobs you like!")
        except Exception as e:
            st.error(f"Error loading saved jobs: {e}")
