from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import pickle
import pandas as pd
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity
import os

app = FastAPI()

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
    except Exception as e:
        print(f"Error loading models: {e}")
        raise RuntimeError("Failed to load models")

# Load data on startup
load_data()

class SearchRequest(BaseModel):
    query: str
    top_k: int = 20 # Increased default limit significantly

@app.get("/")
def home():
    return {"message": "Job Recommendation API is Running"}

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
