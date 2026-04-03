"""
Resume Parser — Extracts structured profile data from PDF/DOCX resumes using NLP.
"""

import re
import io
from typing import List, Dict, Any

import spacy
from PyPDF2 import PdfReader
from docx import Document


# ── Load spaCy model ────────────────────────────────────────────────────────
try:
    nlp = spacy.load("en_core_web_sm")
except OSError:
    # Auto-download if missing
    from spacy.cli import download
    download("en_core_web_sm")
    nlp = spacy.load("en_core_web_sm")


# ── Curated Skills List ─────────────────────────────────────────────────────
TECH_SKILLS = {
    # Programming Languages
    "python", "java", "javascript", "typescript", "c++", "c#", "c", "ruby",
    "go", "golang", "rust", "swift", "kotlin", "php", "scala", "r", "matlab",
    "perl", "shell", "bash", "powershell", "sql", "html", "css", "sass",
    "dart", "lua", "haskell", "elixir", "clojure", "objective-c",

    # Frameworks & Libraries
    "react", "angular", "vue", "vue.js", "next.js", "nextjs", "nuxt",
    "django", "flask", "fastapi", "spring", "spring boot", "express",
    "node.js", "nodejs", ".net", "asp.net", "rails", "ruby on rails",
    "laravel", "symfony", "gin", "fiber", "svelte", "gatsby", "remix",
    "streamlit", "gradio", "tkinter", "qt", "electron", "flutter",
    "react native", "swiftui", "jetpack compose",

    # Data Science & ML
    "machine learning", "deep learning", "natural language processing", "nlp",
    "computer vision", "tensorflow", "pytorch", "keras", "scikit-learn",
    "sklearn", "pandas", "numpy", "scipy", "matplotlib", "seaborn",
    "plotly", "opencv", "spacy", "nltk", "hugging face", "huggingface",
    "transformers", "langchain", "llm", "large language models",
    "data science", "data analysis", "data engineering", "data mining",
    "statistics", "regression", "classification", "clustering",
    "neural networks", "cnn", "rnn", "lstm", "gpt", "bert", "xgboost",
    "random forest", "svm", "reinforcement learning", "generative ai",
    "prompt engineering", "rag", "fine-tuning", "mlops",

    # Cloud & DevOps
    "aws", "amazon web services", "azure", "gcp", "google cloud",
    "docker", "kubernetes", "k8s", "terraform", "ansible", "jenkins",
    "ci/cd", "github actions", "gitlab ci", "circleci", "travis ci",
    "linux", "unix", "nginx", "apache", "serverless", "lambda",
    "cloudformation", "helm", "argocd", "prometheus", "grafana",
    "datadog", "splunk", "elk", "elasticsearch", "logstash", "kibana",

    # Databases
    "mysql", "postgresql", "postgres", "mongodb", "redis", "cassandra",
    "dynamodb", "sqlite", "oracle", "sql server", "mariadb", "neo4j",
    "firebase", "firestore", "supabase", "cockroachdb", "snowflake",
    "bigquery", "redshift", "databricks",

    # Tools & Platforms
    "git", "github", "gitlab", "bitbucket", "jira", "confluence",
    "slack", "trello", "figma", "sketch", "adobe xd", "photoshop",
    "postman", "swagger", "rest api", "restful", "graphql", "grpc",
    "kafka", "rabbitmq", "celery", "airflow", "spark", "hadoop",
    "tableau", "power bi", "looker", "excel", "vba",

    # Soft Skills
    "leadership", "communication", "teamwork", "problem solving",
    "project management", "agile", "scrum", "kanban", "mentoring",
    "critical thinking", "time management", "collaboration",
    "presentation", "stakeholder management",
}

# ── Degree Patterns (applied per-line to avoid grabbing addresses/noise) ─────
DEGREE_PATTERNS = [
    r"(?:ph\.?d\.?|doctor(?:ate)?)\s*(?:in|of)?\s*([\w\s]{0,40})",
    r"(?:m\.?s\.?|m\.?sc\.?|master(?:'?s)?)\s*(?:in|of)?\s*([\w\s]{0,40})",
    r"(?:m\.?b\.?a\.?)\b[\s.]*([\w\s]{0,30})",
    r"(?:m\.?tech\.?|m\.?e\.?)\s*(?:in|of)?\s*([\w\s]{0,40})",
    r"(?:b\.?s\.?|b\.?sc\.?|bachelor(?:'?s)?)\s*(?:in|of)?\s*([\w\s]{0,40})",
    r"(?:b\.?tech\.?|b\.?e\.?)\s*(?:in|of)?\s*([\w\s]{0,40})",
    r"(?:b\.?c\.?a\.?|m\.?c\.?a\.?)\b[\s.]*([\w\s]{0,30})",
    r"(?:b\.?b\.?a\.?)\b[\s.]*([\w\s]{0,30})",
    r"(?:diploma)\s*(?:in|of)?\s*([\w\s]{0,40})",
]

# Words that signal junk trailing into a degree match
_NOISE_WORDS = {
    "contact", "address", "phone", "email", "gender", "road", "nagar",
    "city", "state", "pin", "zip", "street", "basic", "knowledge",
    "objective", "summary", "profile", "declaration", "reference",
}


def _clean_degree(raw: str) -> str:
    """Trim a raw degree capture: drop trailing noise words / numbers / punctuation."""
    # Remove trailing digits-only tokens (pin codes like 360005)
    cleaned = re.sub(r"\b\d{5,}\b.*", "", raw)
    # Remove everything after a noise word
    words = cleaned.split()
    final = []
    for w in words:
        if w.lower() in _NOISE_WORDS:
            break
        final.append(w)
    return " ".join(final).strip(" ,.-")


def extract_education(text: str) -> List[Dict[str, str]]:
    """Extracts education entries from resume text (line-by-line to avoid greedy spill)."""
    education = []

    # Work line-by-line so patterns never span across addresses / other sections
    for line in text.split("\n"):
        line = line.strip()
        if not line or len(line) < 3:
            continue

        for pattern in DEGREE_PATTERNS:
            match = re.search(pattern, line, re.IGNORECASE)
            if match:
                # Full match = degree keyword + captured field-of-study
                degree_raw = match.group(0).strip()
                degree_text = _clean_degree(degree_raw)

                if len(degree_text) < 3:
                    continue  # too short to be real

                # Cap length
                degree_text = degree_text[:60].strip()

                # Find a year in the same line
                year_match = re.search(r"((?:19|20)\d{2})", line)
                education.append({
                    "degree": degree_text,
                    "year": year_match.group(1) if year_match else None,
                })
                break  # one match per line is enough

    # Deduplicate
    seen = set()
    unique_edu = []
    for edu in education:
        key = edu["degree"].lower()[:30]
        if key not in seen:
            seen.add(key)
            unique_edu.append(edu)

    return unique_edu[:5]  # Max 5 entries

# ── Experience Patterns ──────────────────────────────────────────────────────
EXPERIENCE_DURATION_PATTERN = re.compile(
    r"(\d+)\+?\s*(?:years?|yrs?)\s*(?:of)?\s*(?:experience|exp\.?)?",
    re.IGNORECASE,
)

DATE_RANGE_PATTERN = re.compile(
    r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*[\s,]*\d{4})"
    r"\s*[-–—to]+\s*"
    r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*[\s,]*\d{4}|[Pp]resent|[Cc]urrent)",
    re.IGNORECASE,
)

JOB_TITLE_KEYWORDS = [
    "engineer", "developer", "analyst", "scientist", "manager", "designer",
    "architect", "consultant", "specialist", "coordinator", "director",
    "lead", "intern", "associate", "administrator", "technician", "officer",
    "executive", "head", "vp", "president", "founder", "cto", "ceo", "cfo",
]


# ═════════════════════════════════════════════════════════════════════════════
# Text Extraction
# ═════════════════════════════════════════════════════════════════════════════

def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extracts all text from a PDF file."""
    reader = PdfReader(io.BytesIO(file_bytes))
    text_parts = []
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text_parts.append(page_text)
    return "\n".join(text_parts)


def extract_text_from_docx(file_bytes: bytes) -> str:
    """Extracts all text from a DOCX file."""
    doc = Document(io.BytesIO(file_bytes))
    text_parts = []
    for para in doc.paragraphs:
        if para.text.strip():
            text_parts.append(para.text)
    # Also extract from tables
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                text_parts.append(row_text)
    return "\n".join(text_parts)


# ═════════════════════════════════════════════════════════════════════════════
# NLP Extraction
# ═════════════════════════════════════════════════════════════════════════════

def extract_personal_info(text: str) -> Dict[str, Any]:
    """Extracts personal/contact details from resume text."""
    info = {}

    # Name — typically the very first non-empty line
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    if lines:
        for idx in range(min(3, len(lines))): # Check first 3 lines
            line = lines[idx]
            # Clean common prefixes
            cleaned = re.sub(r"^(?:Full Name|Name|Candidate Name|Contact)\s*[:;\-–—]?\s*", "", line, flags=re.I).strip()
            
            # If short and doesn't look like a heading/section, treat as name
            if 3 < len(cleaned) < 60 and not re.search(r"(resume|curriculum|vitae|objective|summary|profile|contacts)", cleaned, re.I):
                info["name"] = cleaned
                break

    # Email
    email_match = re.search(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", text)
    if email_match:
        info["email"] = email_match.group(0)

    # Phone
    phone_match = re.search(r"(?:\+?\d{1,3}[\s\-]?)?(?:\(?\d{2,5}\)?[\s\-]?)?\d{5,10}", text)
    if phone_match:
        phone = phone_match.group(0).strip()
        # Only keep if it looks like a real phone (7+ digits)
        digits_only = re.sub(r"\D", "", phone)
        if 7 <= len(digits_only) <= 15:
            info["phone"] = phone

    # Address — look for lines with typical address keywords
    for line in lines:
        line_lower = line.lower()
        if any(kw in line_lower for kw in ["address", "street", "road", "nagar", "city", "district", "pin", "zip"]):
            # Clean the label prefix like "Address:" or "Address -"
            cleaned = re.sub(r"^(?:address|permanent address|current address)\s*[:;\-–—]?\s*", "", line, flags=re.I).strip()
            if cleaned and len(cleaned) > 5:
                info["address"] = cleaned
                break

    # LinkedIn
    linkedin_match = re.search(r"(?:linkedin\.com/in/|linkedin\s*:?\s*)(\S+)", text, re.I)
    if linkedin_match:
        info["linkedin"] = linkedin_match.group(0).strip()

    # GitHub
    github_match = re.search(r"(?:github\.com/|github\s*:?\s*)(\S+)", text, re.I)
    if github_match:
        info["github"] = github_match.group(0).strip()

    # Date of Birth
    dob_match = re.search(r"(?:d\.?o\.?b\.?|date of birth)\s*[:;\-–—]?\s*(.{5,30})", text, re.I)
    if dob_match:
        info["date_of_birth"] = dob_match.group(1).strip()

    # Gender
    gender_match = re.search(r"(?:gender|sex)\s*[:;\-–—]?\s*(male|female|other|non[\s-]?binary)", text, re.I)
    if gender_match:
        info["gender"] = gender_match.group(1).strip().title()

    return info


def extract_skills(text: str) -> List[str]:
    """Extracts skills by matching against curated skills list."""
    text_lower = text.lower()
    found_skills = []

    for skill in TECH_SKILLS:
        # Use word boundary matching for short skills to avoid false positives
        if len(skill) <= 2:
            pattern = rf"\b{re.escape(skill)}\b"
            if re.search(pattern, text_lower):
                found_skills.append(skill.upper() if len(skill) <= 3 else skill.title())
        else:
            if skill in text_lower:
                found_skills.append(skill.title())

    return sorted(set(found_skills))


def extract_education(text: str) -> List[Dict[str, str]]:
    """Extracts education entries from resume text."""
    education = []

    for pattern in DEGREE_PATTERNS:
        matches = re.finditer(pattern, text, re.IGNORECASE)
        for match in matches:
            degree_text = match.group(0).strip()
            # Clean up: limit to ~80 chars to avoid catching too much
            degree_text = degree_text[:80].strip()
            if len(degree_text) > 5:
                # Try to find a year near this match
                year_match = re.search(r"((?:19|20)\d{2})", text[max(0, match.start()-50):match.end()+50])
                education.append({
                    "degree": degree_text,
                    "year": year_match.group(1) if year_match else None,
                })

    # Deduplicate
    seen = set()
    unique_edu = []
    for edu in education:
        key = edu["degree"].lower()[:30]
        if key not in seen:
            seen.add(key)
            unique_edu.append(edu)

    return unique_edu[:5]  # Max 5 entries


def extract_experience(text: str) -> List[Dict[str, Any]]:
    """Extracts work experience details from resume text."""
    experience = []

    # Extract total years of experience
    total_years = None
    years_match = EXPERIENCE_DURATION_PATTERN.search(text)
    if years_match:
        total_years = int(years_match.group(1))

    # Extract date ranges indicating job periods
    date_ranges = DATE_RANGE_PATTERN.findall(text)

    # Extract job titles using NLP
    doc = nlp(text)
    lines = text.split("\n")

    for line in lines:
        line_stripped = line.strip()
        if not line_stripped or len(line_stripped) < 5:
            continue

        # Check if line looks like a job title
        line_lower = line_stripped.lower()
        is_title_line = any(kw in line_lower for kw in JOB_TITLE_KEYWORDS)

        if is_title_line and len(line_stripped) < 100:
            # Try to find a company name (look for ORG entities in nearby text)
            line_doc = nlp(line_stripped)
            orgs = [ent.text for ent in line_doc.ents if ent.label_ == "ORG"]

            experience.append({
                "title": line_stripped,
                "company": orgs[0] if orgs else None,
                "duration": None,
            })

    # If we found date ranges, try to associate them
    for i, date_range in enumerate(date_ranges):
        if i < len(experience):
            experience[i]["duration"] = f"{date_range[0]} - {date_range[1]}"

    if total_years and not experience:
        experience.append({
            "title": "Professional Experience",
            "company": None,
            "duration": f"{total_years}+ years",
        })

    return experience[:10]  # Max 10 entries


def extract_job_roles(text: str, skills: List[str]) -> List[str]:
    """Infers likely target job roles from the resume content."""
    roles = set()

    # Common role patterns
    role_patterns = [
        r"((?:senior|junior|lead|principal|staff|chief)?\s*(?:software|web|full[\s-]?stack|front[\s-]?end|back[\s-]?end|mobile|devops|cloud|data|ml|ai|machine learning|platform|systems?|qa|test|security|network)\s*(?:engineer|developer|architect|scientist|analyst))",
        r"((?:project|product|program|engineering|technical|delivery)\s*manager)",
        r"((?:data|business|systems?|financial|research)\s*analyst)",
        r"((?:ux|ui|ux/ui|graphic|product|visual|interaction)\s*designer)",
        r"((?:technical|content|api)\s*writer)",
        r"((?:data|database|site reliability|cloud|infrastructure|platform)\s*engineer)",
        r"(data\s*scientist)",
        r"((?:solutions?|management|it|technology)\s*consultant)",
    ]

    for pattern in role_patterns:
        matches = re.finditer(pattern, text, re.IGNORECASE)
        for match in matches:
            role = match.group(1).strip().title()
            if len(role) > 3:
                roles.add(role)

    # Infer from skills if no explicit roles found
    if not roles:
        skill_set = {s.lower() for s in skills}
        if skill_set & {"python", "machine learning", "deep learning", "tensorflow", "pytorch"}:
            roles.add("Machine Learning Engineer")
        if skill_set & {"react", "angular", "vue", "javascript", "typescript"}:
            roles.add("Frontend Developer")
        if skill_set & {"django", "flask", "fastapi", "node.js", "express"}:
            roles.add("Backend Developer")
        if skill_set & {"docker", "kubernetes", "aws", "terraform", "ci/cd"}:
            roles.add("DevOps Engineer")
        if skill_set & {"pandas", "numpy", "data analysis", "tableau", "power bi"}:
            roles.add("Data Analyst")
        if skill_set & {"figma", "sketch", "adobe xd"}:
            roles.add("UI/UX Designer")
        if skill_set & {"sql", "postgresql", "mysql", "mongodb"}:
            roles.add("Database Engineer")

    return list(roles)[:5]


def calculate_resume_score(profile: Dict[str, Any], raw_text: str) -> Dict[str, Any]:
    """Calculates a simulated ATS resume score (0-100) with breakdown."""
    breakdown = {
        "Contact Info": 0,
        "Experience": 0,
        "Education": 0,
        "Skills": 0,
        "Formatting": 0
    }
    
    # 1. Has Contact Info (Max 20)
    personal = profile.get("personal_info", {})
    if personal.get("email"): breakdown["Contact Info"] += 5
    if personal.get("phone"): breakdown["Contact Info"] += 5
    if personal.get("linkedin"): breakdown["Contact Info"] += 5
    if personal.get("github"): breakdown["Contact Info"] += 5
    elif personal.get("address"): breakdown["Contact Info"] += 5
    
    # 2. Has Experience Section (Max 25)
    exp = profile.get("experience", [])
    if exp:
        breakdown["Experience"] += 10
        breakdown["Experience"] += min(15, len(exp) * 5)
    
    # 3. Has Education (Max 15)
    edu = profile.get("education", [])
    if edu:
        breakdown["Education"] += 10
        if any(e.get("year") for e in edu):
            breakdown["Education"] += 5
            
    # 4. Skills Match & Volume (Max 25)
    skills = profile.get("skills", [])
    if skills:
        breakdown["Skills"] += 10
        breakdown["Skills"] += min(15, len(skills))
        
    # 5. Length & Formatting Heuristics (Max 15)
    text_len = len(raw_text)
    if 1000 < text_len < 4000:
        breakdown["Formatting"] += 15
    elif text_len > 4000:
        breakdown["Formatting"] += 10
    else:
        breakdown["Formatting"] += 5

    total = sum(breakdown.values())
    return {
        "total": min(100, max(0, total)),
        "breakdown": breakdown
    }


# ═════════════════════════════════════════════════════════════════════════════
# Main Parser
# ═════════════════════════════════════════════════════════════════════════════

def parse_resume(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    """
    Parses a resume file and returns a structured profile.

    Args:
        file_bytes: Raw bytes of the uploaded file
        filename: Original filename to determine format

    Returns:
        Structured JSON profile dict
    """
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""

    # 1. Extract text
    if ext == "pdf":
        raw_text = extract_text_from_pdf(file_bytes)
    elif ext in ("docx", "doc"):
        raw_text = extract_text_from_docx(file_bytes)
    else:
        raise ValueError(f"Unsupported file format: .{ext}. Please upload a PDF or DOCX file.")

    if not raw_text or len(raw_text.strip()) < 20:
        raise ValueError("Could not extract meaningful text from the resume. Please check the file.")

    # 2. Extract structured data
    personal_info = extract_personal_info(raw_text)
    skills = extract_skills(raw_text)
    education = extract_education(raw_text)
    experience = extract_experience(raw_text)
    job_roles = extract_job_roles(raw_text, skills)

    # 3. Build summary for embedding (combine key info)
    summary_parts = []
    if job_roles:
        summary_parts.append("Target roles: " + ", ".join(job_roles))
    if skills:
        summary_parts.append("Skills: " + ", ".join(skills))
    if experience:
        titles = [e["title"] for e in experience if e.get("title")]
        if titles:
            summary_parts.append("Experience: " + ", ".join(titles[:5]))
    if education:
        degrees = [e["degree"] for e in education if e.get("degree")]
        if degrees:
            summary_parts.append("Education: " + ", ".join(degrees[:3]))

    summary = ". ".join(summary_parts) if summary_parts else raw_text[:500]

    profile_data = {
        "personal_info": personal_info,
        "skills": skills,
        "experience": experience,
        "education": education,
        "job_roles": job_roles,
        "summary": summary,
        "raw_text_length": len(raw_text),
    }
    
    score_info = calculate_resume_score(profile_data, raw_text)
    profile_data["resume_score"] = score_info["total"]
    profile_data["score_breakdown"] = score_info["breakdown"]
    
    return profile_data
