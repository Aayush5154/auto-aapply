"""Canonical skill taxonomy.

One vocabulary used by resume parsing, JD requirement extraction, scoring and
the tailoring fact-ledger. Aliases collapse to a canonical name so that
"React.js", "ReactJS" and "react" are the same claim, while "Next.js" is not.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.models.enums import SkillCategory


@dataclass(frozen=True)
class SkillDef:
    canonical: str
    category: SkillCategory
    aliases: tuple[str, ...] = ()


def _s(canonical: str, category: SkillCategory, *aliases: str) -> SkillDef:
    return SkillDef(canonical, category, aliases)


SKILLS: tuple[SkillDef, ...] = (
    # Languages
    _s("Python", SkillCategory.language, "python3", "py"),
    _s("JavaScript", SkillCategory.language, "js", "javascript es6", "es6"),
    _s("TypeScript", SkillCategory.language, "ts", "typescript"),
    _s("Java", SkillCategory.language),
    _s("C++", SkillCategory.language, "cpp", "c plus plus"),
    _s("C#", SkillCategory.language, "csharp", "c sharp", ".net c#"),
    _s("C", SkillCategory.language),
    _s("Go", SkillCategory.language, "golang"),
    _s("Rust", SkillCategory.language),
    _s("Ruby", SkillCategory.language),
    _s("PHP", SkillCategory.language),
    _s("Kotlin", SkillCategory.language),
    _s("Swift", SkillCategory.language),
    _s("Scala", SkillCategory.language),
    _s("R", SkillCategory.language),
    _s("MATLAB", SkillCategory.language),
    _s("SQL", SkillCategory.language, "t-sql", "pl/sql"),
    _s("Bash", SkillCategory.language, "shell scripting", "shell", "zsh"),
    _s("HTML", SkillCategory.language, "html5"),
    _s("CSS", SkillCategory.language, "css3"),
    _s("Solidity", SkillCategory.language),
    # Frontend
    _s("React", SkillCategory.framework, "react.js", "reactjs", "react js"),
    _s("Next.js", SkillCategory.framework, "nextjs", "next js"),
    _s("Vue", SkillCategory.framework, "vue.js", "vuejs"),
    _s("Angular", SkillCategory.framework, "angularjs"),
    _s("Svelte", SkillCategory.framework, "sveltekit"),
    _s("Redux", SkillCategory.framework, "redux toolkit", "rtk"),
    _s("Tailwind CSS", SkillCategory.framework, "tailwind", "tailwindcss"),
    _s("Bootstrap", SkillCategory.framework),
    _s("jQuery", SkillCategory.framework),
    _s("React Native", SkillCategory.framework, "react-native"),
    _s("Flutter", SkillCategory.framework),
    _s("Three.js", SkillCategory.framework, "threejs", "three js"),
    _s("Framer Motion", SkillCategory.framework),
    # Backend
    _s("Node.js", SkillCategory.framework, "nodejs", "node", "node js"),
    _s("Express", SkillCategory.framework, "express.js", "expressjs"),
    _s("NestJS", SkillCategory.framework, "nest.js", "nest"),
    _s("Django", SkillCategory.framework),
    _s("Flask", SkillCategory.framework),
    _s("FastAPI", SkillCategory.framework, "fast api"),
    _s("Spring Boot", SkillCategory.framework, "springboot", "spring"),
    _s("GraphQL", SkillCategory.framework, "graph ql"),
    _s("REST APIs", SkillCategory.framework, "rest", "restful", "rest api", "restful apis"),
    _s("gRPC", SkillCategory.framework),
    _s("WebSockets", SkillCategory.framework, "websocket", "socket.io", "socketio"),
    _s("tRPC", SkillCategory.framework),
    _s("Ruby on Rails", SkillCategory.framework, "rails", "ror"),
    _s("Laravel", SkillCategory.framework),
    _s("ASP.NET", SkillCategory.framework, "asp net", ".net core", "dotnet"),
    # Data / AI
    _s("Machine Learning", SkillCategory.domain, "ml", "machine-learning"),
    _s("Deep Learning", SkillCategory.domain, "dl"),
    _s("NLP", SkillCategory.domain, "natural language processing"),
    _s("Computer Vision", SkillCategory.domain, "cv"),
    _s("LLMs", SkillCategory.domain, "large language models", "llm", "generative ai", "genai"),
    _s("PyTorch", SkillCategory.framework, "torch"),
    _s("TensorFlow", SkillCategory.framework, "tf"),
    _s("Keras", SkillCategory.framework),
    _s("scikit-learn", SkillCategory.framework, "sklearn", "scikit learn"),
    _s("Pandas", SkillCategory.framework),
    _s("NumPy", SkillCategory.framework, "numpy"),
    _s("OpenCV", SkillCategory.framework, "open cv"),
    _s("Hugging Face", SkillCategory.framework, "huggingface", "transformers"),
    _s("LangChain", SkillCategory.framework, "lang chain"),
    _s("RAG", SkillCategory.domain, "retrieval augmented generation"),
    _s("Data Analysis", SkillCategory.domain, "data analytics"),
    _s("Data Engineering", SkillCategory.domain),
    _s("Power BI", SkillCategory.tool, "powerbi"),
    _s("Tableau", SkillCategory.tool),
    _s("Apache Spark", SkillCategory.framework, "spark", "pyspark"),
    _s("Airflow", SkillCategory.tool, "apache airflow"),
    _s("Kafka", SkillCategory.framework, "apache kafka"),
    _s("dbt", SkillCategory.tool),
    # Databases
    _s("PostgreSQL", SkillCategory.database, "postgres", "psql", "postgresql"),
    _s("MySQL", SkillCategory.database),
    _s("MongoDB", SkillCategory.database, "mongo"),
    _s("Redis", SkillCategory.database),
    _s("SQLite", SkillCategory.database),
    _s("Elasticsearch", SkillCategory.database, "elastic search"),
    _s("DynamoDB", SkillCategory.database, "dynamo db"),
    _s("Cassandra", SkillCategory.database),
    _s("Snowflake", SkillCategory.database),
    _s("BigQuery", SkillCategory.database, "big query"),
    _s("Supabase", SkillCategory.database),
    _s("Firebase", SkillCategory.database, "firestore"),
    _s("Prisma", SkillCategory.tool, "prisma orm"),
    _s("SQLAlchemy", SkillCategory.tool, "sql alchemy"),
    # Cloud / infra
    _s("AWS", SkillCategory.cloud, "amazon web services", "ec2", "s3", "lambda"),
    _s("GCP", SkillCategory.cloud, "google cloud", "google cloud platform"),
    _s("Azure", SkillCategory.cloud, "microsoft azure"),
    _s("Docker", SkillCategory.cloud, "containerization"),
    _s("Kubernetes", SkillCategory.cloud, "k8s"),
    _s("Terraform", SkillCategory.cloud),
    _s("AWS Lambda", SkillCategory.cloud, "serverless"),
    _s("CI/CD", SkillCategory.tool, "cicd", "continuous integration"),
    _s("GitHub Actions", SkillCategory.tool, "gh actions"),
    _s("Jenkins", SkillCategory.tool),
    _s("Nginx", SkillCategory.tool),
    _s("Linux", SkillCategory.tool, "ubuntu", "unix"),
    _s("Vercel", SkillCategory.cloud),
    _s("Cloudflare", SkillCategory.cloud),
    # Tools
    _s("Git", SkillCategory.tool),
    _s("GitHub", SkillCategory.tool),
    _s("GitLab", SkillCategory.tool),
    _s("Jira", SkillCategory.tool),
    _s("Figma", SkillCategory.tool),
    _s("Postman", SkillCategory.tool),
    _s("Selenium", SkillCategory.tool),
    _s("Playwright", SkillCategory.tool),
    _s("Cypress", SkillCategory.tool),
    _s("Jest", SkillCategory.tool),
    _s("Pytest", SkillCategory.tool, "pytest"),
    _s("Vitest", SkillCategory.tool),
    _s("Webpack", SkillCategory.tool),
    _s("Vite", SkillCategory.tool),
    _s("Celery", SkillCategory.tool),
    _s("RabbitMQ", SkillCategory.tool, "rabbit mq"),
    _s("Stripe", SkillCategory.tool, "stripe api"),
    _s("Twilio", SkillCategory.tool),
    # Mobile / other
    _s("Android", SkillCategory.domain, "android development"),
    _s("iOS", SkillCategory.domain, "ios development"),
    _s("Unity", SkillCategory.tool),
    _s("Blender", SkillCategory.tool),
    _s("Solidity", SkillCategory.language),
    _s("Web3", SkillCategory.domain, "blockchain", "smart contracts"),
    _s("Figma", SkillCategory.tool),
    _s("UI/UX", SkillCategory.domain, "ui ux", "user experience", "ux design"),
    _s("Product Management", SkillCategory.domain, "product manager"),
    _s("Agile", SkillCategory.domain, "scrum", "kanban"),
    _s("System Design", SkillCategory.domain, "distributed systems"),
    _s("Microservices", SkillCategory.domain, "micro services"),
    _s("Operating Systems", SkillCategory.domain, "os"),
    _s("Computer Networks", SkillCategory.domain, "networking", "tcp/ip"),
    _s("DBMS", SkillCategory.domain, "database management"),
    _s("OOP", SkillCategory.domain, "object oriented programming"),
    _s("DSA", SkillCategory.domain, "data structures", "algorithms"),
    _s("Testing", SkillCategory.domain, "unit testing", "test automation"),
    _s("Accessibility", SkillCategory.domain, "a11y", "wcag"),
    _s("Security", SkillCategory.domain, "cybersecurity", "appsec"),
)

# Very short aliases are dangerous with case-insensitive matching ("go", "c", "r").
_CASE_SENSITIVE = {"c", "r", "go", "js", "ts", "ml", "dl", "cv", "ai", "tf", "os", "py"}


def _norm(value: str) -> str:
    value = value.replace("\u2013", "-").replace("\u2014", "-").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", value.strip().lower())


ALIAS_TO_CANONICAL: dict[str, str] = {}
CATEGORY_OF: dict[str, SkillCategory] = {}
CANONICAL_NAMES: list[str] = []

for _def in SKILLS:
    if _def.canonical in CATEGORY_OF:
        continue
    CANONICAL_NAMES.append(_def.canonical)
    CATEGORY_OF[_def.canonical] = _def.category
    ALIAS_TO_CANONICAL[_norm(_def.canonical)] = _def.canonical
    for _alias in _def.aliases:
        ALIAS_TO_CANONICAL.setdefault(_norm(_alias), _def.canonical)

CANONICAL_NAMES = sorted(set(CANONICAL_NAMES), key=len, reverse=True)


def canonicalize(name: str) -> str | None:
    """Map any alias to its canonical skill name, or None if unknown."""
    if not name:
        return None
    return ALIAS_TO_CANONICAL.get(_norm(name))


def category_of(canonical: str) -> SkillCategory:
    return CATEGORY_OF.get(canonical, SkillCategory.other)


_LEFT_BOUNDARY = re.compile(r"[A-Za-z0-9_+#.]")
_RIGHT_BOUNDARY = re.compile(r"[A-Za-z0-9_+#]")
_UPPER = re.compile(r"[A-Z]")

# Prose uses of short ambiguous aliases that are not technology mentions.
_FOLLOW_BLOCKERS: dict[str, tuple[str, ...]] = {
    # "Go-To-Market strategy" and "go to market" are not the Go language.
    "go": ("-to", " to"),
}

_INSENSITIVE_ALIASES: tuple[tuple[str, str], ...] = tuple(
    (alias, canonical)
    for alias, canonical in ALIAS_TO_CANONICAL.items()
    if alias not in _CASE_SENSITIVE
)
# Short aliases such as "go", "c" or "ai" are ordinary words in lower case, so
# they only count when written with some capitalisation ("Go", "C", "AI").
_CASED_ALIASES: tuple[tuple[str, str], ...] = tuple(
    (alias, canonical)
    for alias, canonical in ALIAS_TO_CANONICAL.items()
    if alias in _CASE_SENSITIVE
)


@dataclass
class SkillHit:
    canonical: str
    alias: str
    start: int
    end: int


def _scan(haystack: str, aliases: tuple[tuple[str, str], ...],
          candidates: list[SkillHit], *, require_upper: bool = False,
          original: str = "") -> None:
    """Record every boundary-delimited alias occurrence in `haystack`.

    Substring search is ~30x faster than a 60-branch regex alternation, which
    matters because requirement extraction runs over every ingested listing.
    """
    size = len(haystack)
    for alias, canonical in aliases:
        blockers = _FOLLOW_BLOCKERS.get(alias, ())
        start = 0
        while True:
            index = haystack.find(alias, start)
            if index < 0:
                break
            end = index + len(alias)
            start = end
            if require_upper and not _UPPER.search(original[index:end]):
                continue
            if blockers and haystack.startswith(blockers, end):
                continue
            if index and _LEFT_BOUNDARY.match(haystack[index - 1]):
                continue
            if end < size and _RIGHT_BOUNDARY.match(haystack[end]):
                continue
            candidates.append(SkillHit(canonical, alias, index, end))


def extract_skills(text: str, limit: int = 80) -> list[SkillHit]:
    """Find skills mentioned in free text. Longest, earliest match wins."""
    if not text:
        return []

    candidates: list[SkillHit] = []
    lowered = text.lower()
    _scan(lowered, _INSENSITIVE_ALIASES, candidates)
    _scan(lowered, _CASED_ALIASES, candidates, require_upper=True, original=text)

    # Longest span first, then earliest, then canonical order for determinism.
    candidates.sort(key=lambda h: (-(h.end - h.start), h.start))
    taken: list[tuple[int, int]] = []
    seen: set[str] = set()
    hits: list[SkillHit] = []
    for hit in candidates:
        if hit.canonical in seen:
            continue
        if any(not (hit.end <= a or hit.start >= b) for a, b in taken):
            continue
        taken.append((hit.start, hit.end))
        seen.add(hit.canonical)
        hits.append(hit)
        if len(hits) >= limit:
            break

    hits.sort(key=lambda h: h.start)
    return hits


def normalize_name(name: str) -> str:
    return _norm(name)
