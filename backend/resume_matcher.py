"""
Resume Matcher — Matches parsed resume profiles to job descriptions
using sentence-transformer embeddings + cosine similarity.
"""

import os
import numpy as np
from typing import Dict, Any, List
from sklearn.metrics.pairwise import cosine_similarity
from sentence_transformers import SentenceTransformer
import pickle
import pandas as pd


# ── Load embedding model (lazy singleton) ────────────────────────────────────
_model = None
_job_embeddings = None
_job_df = None


def _get_model() -> SentenceTransformer:
    """Lazily load the sentence-transformer model."""
    global _model
    if _model is None:
        print("Loading sentence-transformer model (all-MiniLM-L6-v2)...")
        _model = SentenceTransformer("all-MiniLM-L6-v2")
        print("Sentence-transformer model loaded.")
    return _model


def _get_job_data():
    """Load job dataframe and compute/cache embeddings."""
    global _job_embeddings, _job_df

    if _job_embeddings is not None and _job_df is not None:
        return _job_df, _job_embeddings

    current_dir = os.path.dirname(os.path.abspath(__file__))
    df_path = os.path.join(current_dir, "df.pkl")
    embeddings_cache_path = os.path.join(current_dir, "job_embeddings.npy")

    # Load the job dataframe
    with open(df_path, "rb") as f:
        _job_df = pickle.load(f)

    # Standardize column names
    col_map = {
        "Job Title": "job",
        "Company Name": "company_name",
        "Location": "location",
        "Job Description": "job_details",
    }
    for old, new in col_map.items():
        if old in _job_df.columns and new not in _job_df.columns:
            _job_df[new] = _job_df[old]

    # Build job text for embedding
    _job_df["_embed_text"] = (
        _job_df.get("job", pd.Series([""] * len(_job_df))).fillna("")
        + " " +
        _job_df.get("job_details", pd.Series([""] * len(_job_df))).fillna("")
    ).str.strip()

    # Try to load cached embeddings
    if os.path.exists(embeddings_cache_path):
        print("Loading cached job embeddings...")
        _job_embeddings = np.load(embeddings_cache_path)
        # Check if cache size matches dataframe
        if len(_job_embeddings) != len(_job_df):
            print("Cache size mismatch, recomputing...")
            _job_embeddings = None

    if _job_embeddings is None:
        print(f"Computing job embeddings for {len(_job_df)} jobs...")
        model = _get_model()
        texts = _job_df["_embed_text"].tolist()
        _job_embeddings = model.encode(texts, show_progress_bar=True, batch_size=64)
        # Cache to disk
        np.save(embeddings_cache_path, _job_embeddings)
        print("Job embeddings computed and cached.")

    return _job_df, _job_embeddings


def match_jobs(profile: Dict[str, Any], top_k: int = 10) -> List[Dict[str, Any]]:
    """
    Match a parsed resume profile to jobs using embedding similarity.

    Args:
        profile: Structured profile dict from resume_parser.parse_resume()
        top_k: Number of top matches to return

    Returns:
        List of top-k job dicts with similarity scores
    """
    model = _get_model()
    job_df, job_embeddings = _get_job_data()

    # Encode the resume summary
    resume_text = profile.get("summary", "")
    if not resume_text:
        return []

    resume_embedding = model.encode([resume_text])

    # Compute cosine similarity
    similarities = cosine_similarity(resume_embedding, job_embeddings).flatten()

    # Get top-k indices
    top_indices = similarities.argsort()[-top_k:][::-1]

    results = []
    for idx in top_indices:
        score = float(similarities[idx])
        if score <= 0:
            continue

        row = job_df.iloc[idx].to_dict()

        job_result = {
            "job": row.get("job", "N/A"),
            "company_name": row.get("company_name", "N/A"),
            "location": row.get("location", "N/A"),
            "job_details": row.get("job_details", ""),
            "similarity_score": round(score, 4),
            "url": row.get("url", ""),
            "tags": row.get("tags", ""),
        }

        # Replace NaN values with None
        for key, val in job_result.items():
            if pd.isna(val) if not isinstance(val, str) else False:
                job_result[key] = None

        results.append(job_result)

    return results
