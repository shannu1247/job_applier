"""Skill name normalization: "JS", "Javascript" and "javascript" are one skill.

Phase 6 (matching) extends this table; keep entries lowercase.
"""

import re

SKILL_ALIASES: dict[str, str] = {
    "js": "javascript",
    "ecmascript": "javascript",
    "ts": "typescript",
    "py": "python",
    "python3": "python",
    "golang": "go",
    "c sharp": "c#",
    "csharp": "c#",
    "cpp": "c++",
    "reactjs": "react",
    "react.js": "react",
    "react js": "react",
    "nextjs": "next.js",
    "next js": "next.js",
    "nodejs": "node.js",
    "node": "node.js",
    "node js": "node.js",
    "vuejs": "vue",
    "vue.js": "vue",
    "expressjs": "express",
    "express.js": "express",
    "postgres": "postgresql",
    "psql": "postgresql",
    "mongo": "mongodb",
    "k8s": "kubernetes",
    "tf": "tensorflow",
    "sklearn": "scikit-learn",
    "scikit learn": "scikit-learn",
    "ml": "machine learning",
    "dl": "deep learning",
    "nlp": "natural language processing",
    "llm": "large language models",
    "llms": "large language models",
    "genai": "generative ai",
    "gen ai": "generative ai",
    "rag": "retrieval augmented generation",
    "aws": "amazon web services",
    "gcp": "google cloud",
    "ci/cd": "ci/cd",
    "cicd": "ci/cd",
    "rest": "rest api",
    "restful": "rest api",
    "rest apis": "rest api",
    "fast api": "fastapi",
    "lang chain": "langchain",
    "lang graph": "langgraph",
}


def canonical_skill(name: str) -> str:
    key = re.sub(r"\s+", " ", name.strip().lower())
    return SKILL_ALIASES.get(key, key)
