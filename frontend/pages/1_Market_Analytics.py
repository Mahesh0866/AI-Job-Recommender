import streamlit as st
import requests
import pandas as pd
import plotly.express as px
from utils import load_css, render_job_cards, render_login_button

st.set_page_config(page_title="Market Analytics | AI Job Recommender", layout="wide", initial_sidebar_state="expanded")
load_css()
render_login_button()

API_URL = "http://127.0.0.1:8000"

st.markdown('<h1 class="app-title" style="text-shadow: 0 0 20px var(--color4);">Market Analytics Dashboard</h1>', unsafe_allow_html=True)
st.markdown('<p class="app-subtitle" style="opacity: 0.9;">Real-time insights on trending skills, in-demand roles, and salary benchmarks.</p>', unsafe_allow_html=True)

# Custom CSS for Streamlit Metric Cards
st.markdown("""
<style>
[data-testid="stMetricValue"] {
    font-size: 34px !important;
    font-weight: 800 !important;
    color: #ffffff !important;
    text-shadow: 0 0 10px rgba(255,255,255,0.2);
}
[data-testid="stMetricLabel"] {
    font-size: 13px !important;
    font-weight: 600 !important;
    color: #aaaaaa !important;
    text-transform: uppercase;
    letter-spacing: 1px;
}
[data-testid="metric-container"] {
    background: rgba(255,255,255,0.05);
    backdrop-filter: blur(15px);
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 16px;
    padding: 24px;
    box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.3);
    transition: transform 0.3s ease, border-color 0.3s ease;
}
[data-testid="metric-container"]:hover {
    transform: translateY(-5px);
    border-color: rgba(255, 255, 255, 0.25);
}
.chart-container {
    background: rgba(255,255,255,0.04);
    backdrop-filter: blur(10px);
    border: 1px solid rgba(255,255,255,0.1);
    border-radius: 20px;
    padding: 15px;
    margin-bottom: 15px;
    box-shadow: 0 10px 40px rgba(0, 0, 0, 0.3);
}
.chart-header {
    font-size: 1.2rem;
    font-weight: 700;
    margin-bottom: 20px;
    display: flex;
    align-items: center;
    gap: 10px;
}
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=3600, show_spinner="Gathering latest market intelligence...")
def fetch_analytics():
    try:
        resp = requests.get(f"{API_URL}/analytics", timeout=10)
        if resp.ok:
            return resp.json()
    except Exception as e:
        st.error(f"Failed to fetch data: {e}")
    return None

data = fetch_analytics()

if data:
    total_jobs = data.get("total_jobs", 0)
    top_role = list(data.get("top_roles", {}).keys())[0] if data.get("top_roles") else "N/A"
    top_skill = list(data.get("trending_skills", {}).keys())[0] if data.get("trending_skills") else "N/A"

    # --- Metrics Row ---
    cols = st.columns(4)
    with cols[0]:
        st.metric("Global Opportunity", f"{total_jobs:,}", delta="↑ 12%")
    with cols[1]:
        st.metric("Hot Role", top_role)
    with cols[2]:
        st.metric("Rising Skill", top_skill, delta="New")
    with cols[3]:
        salaries = data.get("salary_data", [])
        avg_sal = int(pd.Series(salaries).mean()) if salaries else 0
        st.metric("Avg Market Salary", f"${avg_sal:,}" if avg_sal else "N/A", delta="Est.")

    # Removes empty line gap

    # --- Charts Row 1 ---
    col1, col2 = st.columns(2)

    with col1:
        st.markdown('<div class="chart-container">', unsafe_allow_html=True)
        st.markdown('<div class="chart-header" style="color:#ffffff;">📈 Trending Skill Graph</div>', unsafe_allow_html=True)
        skills = data.get("trending_skills", {})
        if skills:
            df_skills = pd.DataFrame(list(skills.items()), columns=['Skill', 'Market Share'])
            df_skills = df_skills.sort_values('Market Share', ascending=True)
            fig = px.bar(df_skills, x='Market Share', y='Skill', orientation='h', 
                         color='Market Share', text='Market Share', color_continuous_scale='Greys', height=320)
            fig.update_traces(textposition='outside')
            fig.update_layout(
                plot_bgcolor='rgba(0,0,0,0)',
                paper_bgcolor='rgba(0,0,0,0)',
                font=dict(color='#ffffff', family='Inter'),
                margin=dict(l=0, r=40, t=10, b=0),
                coloraxis_showscale=False,
                xaxis=dict(showgrid=False, zeroline=False),
                yaxis=dict(showgrid=False)
            )
            st.plotly_chart(fig, use_container_width=True, config={'displayModeBar': False})
        else:
            st.info("Awaiting more data inputs...")
        st.markdown('</div>', unsafe_allow_html=True)

    with col2:
        st.markdown('<div class="chart-container">', unsafe_allow_html=True)
        st.markdown('<div class="chart-header" style="color:#cccccc;">🎯 Role Demand Distribution</div>', unsafe_allow_html=True)
        roles = data.get("top_roles", {})
        if roles:
            df_roles = pd.DataFrame(list(roles.items()), columns=['Role', 'Share'])
            fig = px.pie(df_roles, values='Share', names='Role', hole=0.6,
                         color_discrete_sequence=px.colors.sequential.RdPu, height=320)
            fig.update_layout(
                plot_bgcolor='rgba(0,0,0,0)',
                paper_bgcolor='rgba(0,0,0,0)',
                font=dict(color='#ffffff', family='Inter'),
                margin=dict(l=0, r=100, t=10, b=0),
                showlegend=True,
                legend=dict(orientation="v", yanchor="middle", y=0.5, xanchor="left", x=1.0)
            )
            fig.update_traces(textposition='inside', textinfo='percent')
            st.plotly_chart(fig, use_container_width=True, config={'displayModeBar': False})
        else:
            st.info("Awaiting more data inputs...")
        st.markdown('</div>', unsafe_allow_html=True)

    # --- Charts Row 2 ---
    col3, col4 = st.columns(2)

    with col3:
        st.markdown('<div class="chart-container">', unsafe_allow_html=True)
        st.markdown('<div class="chart-header" style="color:#ffffff;">&#128176; Estimated Annual Compensation</div>', unsafe_allow_html=True)
        salaries = data.get("salary_data", [])
        if salaries:
            df_sal = pd.DataFrame(salaries, columns=['Salary'])
            fig = px.histogram(df_sal, x='Salary', nbins=25, 
                               color_discrete_sequence=['#ffffff'], opacity=0.7, height=320)
            median_sal = df_sal['Salary'].median()
            fig.add_vline(x=median_sal, line_dash="dash", line_color="#FBBF24", annotation_text=f"Median: ${median_sal:,.0f}", annotation_position="top right")
            fig.update_layout(
                plot_bgcolor='rgba(0,0,0,0)',
                paper_bgcolor='rgba(0,0,0,0)',
                font=dict(color='#ffffff', family='Inter'),
                margin=dict(l=10, r=10, t=25, b=10),
                xaxis_title="Salary Range ($)",
                yaxis_title="Position Volume",
                xaxis=dict(gridcolor='rgba(255,255,255,0.05)'),
                yaxis=dict(gridcolor='rgba(255,255,255,0.05)')
            )
            st.plotly_chart(fig, use_container_width=True, config={'displayModeBar': False})
        else:
            st.info("Salary intelligence loading...")
        st.markdown('</div>', unsafe_allow_html=True)

    with col4:
        st.markdown('<div class="chart-container">', unsafe_allow_html=True)
        st.markdown('<div class="chart-header" style="color:#cccccc;">🏢 Workforce Dynamics</div>', unsafe_allow_html=True)
        work_types = data.get("work_types", {})
        if work_types:
            df_wt = pd.DataFrame(list(work_types.items()), columns=['Environment', 'Availability'])
            fig = px.bar(df_wt, x='Environment', y='Availability', color='Environment', text='Availability',
                         color_discrete_sequence=['#ffffff', '#888888', '#cccccc'], height=320)
            fig.update_traces(textposition='outside')
            fig.update_layout(
                plot_bgcolor='rgba(0,0,0,0)',
                paper_bgcolor='rgba(0,0,0,0)',
                font=dict(color='#ffffff', family='Inter'),
                margin=dict(l=0, r=0, t=25, b=0),
                showlegend=False,
                xaxis=dict(showgrid=False),
                yaxis=dict(gridcolor='rgba(255,255,255,0.05)')
            )
            st.plotly_chart(fig, use_container_width=True, config={'displayModeBar': False})
        else:
            st.info("Tracking workplace trends...")
        st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div style="text-align:center; color:rgba(255,255,255,.4); font-size:12px; margin-top:50px;">Data refreshed globally via Adzuna API & AI Intelligence Integration • v2.0</div>', unsafe_allow_html=True)

else:
    st.warning("⚠️ High Traffic or Server Offline. Please ensure the backend intelligence node is active.")

st.markdown("<hr style='border-color: rgba(224,159,62,0.15); margin: 60px 0;'>", unsafe_allow_html=True)
st.markdown('<h2 class="app-title" style="font-size: 28px;">🎯 Recommended for You</h2>', unsafe_allow_html=True)
st.markdown('<p class="app-subtitle">Personalized job matches based on your recent searches, viewed jobs, and saved opportunities.</p>', unsafe_allow_html=True)

try:
    rec_resp = requests.get(f"{API_URL}/user/recommendations", params={"user_id": st.session_state.get("user_id", "default"), "top_k": 9}, timeout=5)
    if rec_resp.ok:
        personalized_jobs = rec_resp.json().get("results", [])
        if personalized_jobs:
            render_job_cards(personalized_jobs)
        else:
            st.info("💡 Start searching and saving jobs to build your personalized recommendation profile!")
    else:
        st.error("Could not fetch personalized recommendations.")
except Exception as e:
    st.error("Could not reach recommendation engine.")
