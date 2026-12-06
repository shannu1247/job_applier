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
    # Phase 6 additions
    "rest api development": "rest api",
    "restful apis": "rest api",
    "restful api": "rest api",
    "amazon aws": "amazon web services",
    "google cloud platform": "google cloud",
    "microsoft azure": "azure",
    "html5": "html",
    "css3": "css",
    "tailwind": "tailwind css",
    "tailwindcss": "tailwind css",
    "springboot": "spring boot",
    "spring-boot": "spring boot",
    "dotnet": ".net",
    "asp.net core": "asp.net",
    "torch": "pytorch",
    "power-bi": "power bi",
    "powerbi": "power bi",
    "ms excel": "excel",
    "microsoft excel": "excel",
    "advanced excel": "excel",
    "mssql": "sql server",
    "ms sql": "sql server",
    "microsoft sql server": "sql server",
    "oop": "object oriented programming",
    "oops": "object oriented programming",
    "object-oriented programming": "object oriented programming",
    "dsa": "data structures and algorithms",
    "data structures & algorithms": "data structures and algorithms",
    "reactnative": "react native",
    "react.js native": "react native",
    "react js native": "react native",
    "github actions": "github actions",
    "gh actions": "github actions",
    "ci cd": "ci/cd",
    "ci / cd": "ci/cd",
    "scikit": "scikit-learn",
    "hugging face": "huggingface",
    "hf transformers": "huggingface",
    "elastic search": "elasticsearch",
    "rabbit mq": "rabbitmq",
    "unit testing": "testing",
    "automated testing": "testing",
    "linux/unix": "linux",
    "unix": "linux",
    "shell scripting": "bash",
    "shell": "bash",
    "amazon s3": "s3",
    "aws s3": "s3",
    "aws ec2": "ec2",
    "aws lambda": "lambda",
    "google bigquery": "bigquery",
    "big query": "bigquery",
    "large language model": "large language models",
    "material ui": "mui",
    "material-ui": "mui",
}


def canonical_skill(name: str) -> str:
    key = re.sub(r"\s+", " ", name.strip().lower())
    return SKILL_ALIASES.get(key, key)


# Knowing the key skill shows you know each listed skill (full credit, "via X").
# Kept conservative: only cases where the first truly requires the second.
IMPLIES: dict[str, set[str]] = {
    "typescript": {"javascript"},
    "react": {"javascript"},
    "next.js": {"react", "javascript"},
    "react native": {"react", "javascript"},
    "vue": {"javascript"},
    "angular": {"typescript", "javascript"},
    "node.js": {"javascript"},
    "express": {"node.js", "javascript", "rest api"},
    "nestjs": {"node.js", "typescript", "rest api"},
    "django": {"python", "rest api"},
    "flask": {"python", "rest api"},
    "fastapi": {"python", "rest api"},
    "pandas": {"python"},
    "numpy": {"python"},
    "scikit-learn": {"python", "machine learning"},
    "pytorch": {"python", "deep learning"},
    "tensorflow": {"python", "deep learning"},
    "keras": {"python", "deep learning"},
    "langchain": {"python", "large language models"},
    "langgraph": {"python", "large language models"},
    "huggingface": {"python", "natural language processing"},
    "deep learning": {"machine learning"},
    "spring boot": {"java", "rest api"},
    "spring": {"java"},
    "asp.net": {".net", "c#"},
    "postgresql": {"sql"},
    "mysql": {"sql"},
    "sqlite": {"sql"},
    "sql server": {"sql"},
    "oracle": {"sql"},
    "bigquery": {"sql"},
    "github": {"git"},
    "gitlab": {"git"},
    "github actions": {"ci/cd", "git"},
    "jenkins": {"ci/cd"},
    "kubernetes": {"docker"},
    "s3": {"amazon web services"},
    "ec2": {"amazon web services"},
    "lambda": {"amazon web services"},
    "tailwind css": {"css"},
    "sass": {"css"},
    "jest": {"testing"},
    "pytest": {"testing", "python"},
    "react testing library": {"testing"},
    "redux": {"react"},
}

# Close but not the same: half credit, shown as "related".
RELATED: dict[str, set[str]] = {
    "postgresql": {"mysql", "sql server", "oracle", "sqlite"},
    "mysql": {"postgresql", "sql server", "oracle", "sqlite"},
    "sql server": {"postgresql", "mysql", "oracle"},
    "mongodb": {"dynamodb", "cassandra", "couchdb", "firebase"},
    "nosql": {"mongodb", "dynamodb", "cassandra", "redis", "firebase"},
    "amazon web services": {"google cloud", "azure"},
    "google cloud": {"amazon web services", "azure"},
    "azure": {"amazon web services", "google cloud"},
    "cloud": {"amazon web services", "google cloud", "azure"},
    "react": {"vue", "angular", "svelte"},
    "vue": {"react", "angular", "svelte"},
    "angular": {"react", "vue"},
    "django": {"flask", "fastapi"},
    "flask": {"django", "fastapi"},
    "fastapi": {"django", "flask"},
    "kafka": {"rabbitmq", "redis"},
    "rabbitmq": {"kafka"},
    "tableau": {"power bi", "looker"},
    "power bi": {"tableau", "looker"},
    "pytorch": {"tensorflow", "keras"},
    "tensorflow": {"pytorch", "keras"},
    "java": {"kotlin"},
    "kotlin": {"java"},
    "gitlab ci": {"github actions", "jenkins"},
    "terraform": {"pulumi", "cloudformation"},
    "graphql": {"rest api"},
    "c++": {"c"},
}


def aliases_of(canonical: str) -> set[str]:
    """Every spelling that maps to this canonical skill, including itself."""
    return {canonical} | {k for k, v in SKILL_ALIASES.items() if v == canonical}


# Skills too short or too common to find safely inside free text ("go", "c", "r").
_UNSAFE_IN_TEXT = {"go", "c", "r", "d", "v", "sql server", "lambda", "spring", "express",
                   "shell", "rest", "testing", "cloud", "oracle", "swift"}  # fmt: skip


def _skill_pattern(spelling: str) -> re.Pattern[str]:
    return re.compile(r"(?<![a-z0-9+#])" + re.escape(spelling) + r"(?![a-z0-9+#])")


def mentioned_in(canonical: str, text_lower: str) -> bool:
    """True if a skill is named in free text (already lower-cased), on word boundaries."""
    if canonical in _UNSAFE_IN_TEXT:
        return False
    spellings = {s for s in aliases_of(canonical) if len(s) > 2 and s not in _UNSAFE_IN_TEXT}
    return any(_skill_pattern(s).search(text_lower) for s in spellings)
