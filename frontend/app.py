import streamlit as st
import requests
import re

API_URL = "http://127.0.0.1:8000"

st.set_page_config(page_title="AI Job Recommender", layout="wide")

# ── Global CSS ──────────────────────────────────────────────────────────────
st.markdown("""
<style>
/* Hide selectbox arrow */
div[data-baseweb="select"] svg { display: none; }

/* Card */
.job-card {
    background: #111827;
    border: 1px solid #1f2937;
    border-radius: 12px;
    padding: 18px;
    height: 480px;          /* STRICT FIXED HEIGHT */
    display: flex;
    flex-direction: column;
    gap: 8px;
    transition: transform .25s ease, box-shadow .25s ease, border-color .25s ease;
    overflow: hidden;
    box-sizing: border-box;
    margin-bottom: 16px;
}
.job-card:hover {
    transform: translateY(-5px);
    box-shadow: 0 12px 28px rgba(0,180,216,.3);
    border-color: #00B4D8;
}

/* Title – clamp to 2 lines */
.job-title {
    color: #f9fafb;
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

/* Meta row */
.job-meta {
    color: #9ca3af;
    font-size: 12px;
    flex-shrink: 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

/* Score */
.job-score {
    color: #00B4D8;
    font-size: 13px;
    font-weight: 600;
    flex-shrink: 0;
}

/* Snapshot */
.job-snapshot {
    background: rgba(0,180,216,.08);
    border-left: 3px solid #00B4D8;
    padding: 6px 10px;
    border-radius: 4px;
    font-size: 12px;
    color: #d1d5db;
    flex-shrink: 0;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
}

/* Description scroll box */
.job-desc {
    flex: 1 1 0;
    overflow-y: auto;
    background: #1f2937;
    border-radius: 6px;
    padding: 10px;
    font-size: 12px;
    color: #d1d5db;
    line-height: 1.55;
}
.job-desc::-webkit-scrollbar { width: 5px; }
.job-desc::-webkit-scrollbar-track { background: #111827; }
.job-desc::-webkit-scrollbar-thumb { background: #00B4D8; border-radius: 3px; }

/* Apply button */
.apply-btn {
    display: block;
    text-align: center;
    background: transparent;
    color: #00B4D8;
    border: 1px solid #00B4D8;
    padding: 8px 0;
    border-radius: 6px;
    text-decoration: none;
    font-size: 13px;
    font-weight: 600;
    flex-shrink: 0;
    transition: background .2s, color .2s;
}
.apply-btn:hover { background: #00B4D8; color: #fff; }
.no-apply {
    display: block;
    text-align: center;
    color: #4b5563;
    border: 1px dashed #374151;
    padding: 8px 0;
    border-radius: 6px;
    font-size: 12px;
    flex-shrink: 0;
}
</style>
""", unsafe_allow_html=True)

st.title("🤖 AI Job Recommendation System")
st.caption("Type a job title or skill to get personalised recommendations.")

# ── Fetch titles for autocomplete ───────────────────────────────────────────
@st.cache_data(show_spinner=False)
def get_titles():
    try:
        r = requests.get(f"{API_URL}/titles", timeout=5)
        if r.ok:
            return r.json().get("titles", [])
    except Exception:
        pass
    return []

all_titles = get_titles()
query = st.selectbox(
    "Search",
    [""] + all_titles,
    index=0,
    placeholder="Type e.g. 'Python Developer', 'Data Analyst'…",
    label_visibility="collapsed",
)

# ── Results ──────────────────────────────────────────────────────────────────
if query:
    with st.spinner("Searching…"):
        try:
            resp = requests.post(
                f"{API_URL}/recommend",
                json={"query": query, "top_k": 100},
                timeout=20,
            )
            if resp.ok:
                results = resp.json().get("results", [])
            else:
                results = []
                st.error("Backend error.")
        except Exception as e:
            results = []
            st.error(f"Connection error: {e}")

    if results:
        st.success(f"✅ **{len(results)}** recommendations for **'{query}'**")

        for i in range(0, len(results), 3):
            cols = st.columns(3)
            for j in range(3):
                if i + j >= len(results):
                    break
                job = results[i + j]
                col = cols[j]

                title_text  = (job.get("job") or "Job Title N/A")[:80]
                company     = (job.get("company_name") or job.get("company") or "N/A")[:60]
                location    = (job.get("location") or "N/A")[:50]
                score       = job.get("similarity_score", 0)
                tags        = job.get("tags") or ""
                description = job.get("job_details") or job.get("Job Description") or ""
                url         = job.get("url") or ""

                # Clean description – strip extra blank lines, keep plain text
                description = re.sub(r'\n{3,}', '\n\n', description).strip()
                # Replace newlines with <br> for HTML display
                desc_html = description.replace("\n", "<br>")

                # Snapshot (max 120 chars)
                snap = tags[:120] + ("…" if len(tags) > 120 else "") if tags else ""
                snap_block = (
                    f'<div class="job-snapshot">💡 <strong>Snapshot:</strong> {snap}</div>'
                    if snap else ""
                )

                # Apply button — always show one
                if url:
                    apply_block = f'<a class="apply-btn" href="{url}" target="_blank">👉 Apply Now</a>'
                else:
                    # LinkedIn job search for this title + company
                    li_query = requests.utils.quote(f"{title_text}")
                    li_company = requests.utils.quote(f"{company}")
                    linkedin_url = f"https://www.linkedin.com/jobs/search/?keywords={li_query}&company={li_company}"
                    apply_block = f'<a class="apply-btn" href="{linkedin_url}" target="_blank"><img src="https://cdn-icons-png.flaticon.com/16/174/174857.png" style="vertical-align:middle;margin-right:5px;">Apply on LinkedIn</a>'

                card_html = f"""
<div class="job-card">
  <p class="job-title">{title_text}</p>
  <div class="job-meta">🏢 <strong style="color:#e5e7eb">{company}</strong> &nbsp;|&nbsp; 📍 {location}</div>
  <div class="job-score">🔥 Match Score: {score:.2f}</div>
  {snap_block}
  <div class="job-desc">
    <strong style="color:#9ca3af;font-size:11px;text-transform:uppercase;letter-spacing:.5px;">Description</strong><br><br>
    {desc_html}
  </div>
  {apply_block}
</div>"""

                col.markdown(card_html, unsafe_allow_html=True)
    elif query:
        st.warning("No recommendations found. Try different keywords.")
