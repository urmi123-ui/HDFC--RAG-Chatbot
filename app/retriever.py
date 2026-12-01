import json
import math
import os
import re
from collections import Counter
import yaml

# Load corpus config
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CONFIG_PATH = os.path.join(BASE_DIR, "config", "corpus.yaml")
INDEX_DIR = os.path.join(BASE_DIR, "data", "index")
CHUNKS_PATH = os.path.join(BASE_DIR, "data", "processed", "all_chunks.json")

_CACHED_CHUNKS = None

def load_schemes():
    if not os.path.exists(CONFIG_PATH):
        return []
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    return config.get("schemes", [])

SCHEMES = load_schemes()

def resolve_scheme(query: str) -> dict:
    """
    Tries to map a user query to one of the 12 schemes defined in corpus.yaml.
    """
    query_clean = query.lower()
    
    # Specific keywords mapping for each scheme slug
    scheme_keywords = {
        "hdfc-pharma-and-healthcare-fund-direct-growth": ["pharma", "healthcare"],
        "hdfc-nifty-50-index-fund-direct-growth": ["nifty 50", "nifty50", "nifty"],
        "hdfc-balanced-advantage-fund-direct-growth": ["balanced advantage", "baf", "balanced"],
        "hdfc-gold-etf-fund-of-fund-direct-plan-growth": ["gold"],
        "hdfc-small-cap-fund-direct-growth": ["small cap", "smallcap"],
        "hdfc-defence-fund-direct-growth": ["defence", "defense"],
        "hdfc-mid-cap-fund-direct-growth": ["mid cap", "midcap"],
        "hdfc-silver-etf-fof-direct-growth": ["silver"],
        "hdfc-short-term-opportunities-fund-direct-growth": ["short term", "shortterm", "opportunities"],
        "hdfc-focused-fund-direct-growth": ["focused"],
        "hdfc-multi-cap-fund-direct-growth": ["multi cap", "multicap"],
        "hdfc-equity-fund-direct-growth": ["equity fund", "equity"]
    }
    
    # Iterate and look for matched keyword
    for slug, keywords in scheme_keywords.items():
        for kw in keywords:
            if kw in query_clean:
                for s in SCHEMES:
                    if s["slug"] == slug:
                        return s
                        
    # General fallback matching of slug or name parts
    for s in SCHEMES:
        name_clean = s["name"].lower()
        slug_clean = s["slug"].lower()
        if slug_clean in query_clean or name_clean in query_clean:
            return s
            
    return None

def detect_section_intent(query: str) -> str:
    """
    Identifies target section intent in query.
    """
    query_clean = query.lower()
    
    intents = {
        "expense_ratio": ["expense", "ratio", "fee", "cost"],
        "exit_load": ["exit", "load", "redeem", "redemption"],
        "minimum_investment": ["minimum", "sip", "lumpsum", "invest", "limit"],
        "benchmark": ["benchmark", "index"],
        "fund_management": ["manager", "management", "managed by", "education", "experience", "bio"],
        "tax": ["tax", "taxation", "stcg", "ltcg"],
        "investment_objective": ["objective", "goal"],
        "fund_house": ["fund house", "amc", "mutual fund house"]
    }
    
    for section, keywords in intents.items():
        if any(kw in query_clean for kw in keywords):
            return section
            
    return None

def _load_chunks_json() -> list:
    """Loads and caches pre-processed chunks from all_chunks.json."""
    global _CACHED_CHUNKS
    if _CACHED_CHUNKS is None:
        if not os.path.exists(CHUNKS_PATH):
            return []
        with open(CHUNKS_PATH, "r", encoding="utf-8") as f:
            _CACHED_CHUNKS = json.load(f)
    return _CACHED_CHUNKS


def _tokenize(text: str) -> list:
    return re.findall(r"[a-z0-9]+", text.lower())


def _retrieve_from_json(query: str, scheme: dict, section: str, top_k: int) -> list:
    """Lightweight pure-Python BM25-style retriever for serverless environments."""
    all_chunks = _load_chunks_json()
    if not all_chunks:
        return []

    candidates = (
        [c for c in all_chunks if c.get("metadata", {}).get("slug") == scheme["slug"]]
        if scheme
        else all_chunks
    )
    if not candidates:
        candidates = all_chunks

    query_tokens = _tokenize(query)
    doc_tokens_list = [_tokenize(c.get("text", "")) for c in candidates]
    n_docs = len(candidates)
    avg_dl = sum(len(t) for t in doc_tokens_list) / max(n_docs, 1)

    df = Counter()
    for tokens in doc_tokens_list:
        for tok in set(tokens):
            df[tok] += 1

    k1, b = 1.5, 0.75
    scored = []
    for chunk, doc_tokens in zip(candidates, doc_tokens_list):
        tf = Counter(doc_tokens)
        dl = len(doc_tokens)
        score = 0.0
        for qt in query_tokens:
            if qt in tf:
                idf = math.log((n_docs - df[qt] + 0.5) / (df[qt] + 0.5) + 1.0)
                num = tf[qt] * (k1 + 1.0)
                den = tf[qt] + k1 * (1.0 - b + b * (dl / max(avg_dl, 1.0)))
                score += idf * (num / den)

        if section and chunk.get("metadata", {}).get("section") == section:
            score += 5.0

        scored.append((score, chunk))

    scored.sort(key=lambda item: item[0], reverse=True)
    limit = max(top_k, 6 if scheme else 5)
    return [
        {
            "id": chunk["id"],
            "text": chunk["text"],
            "metadata": chunk["metadata"],
            "distance": round(1.0 / (1.0 + max(score, 0.0)), 4),
        }
        for score, chunk in scored[:limit]
    ]


def _retrieve_with_chromadb(query: str, scheme: dict, section: str) -> list:
    """Queries local ChromaDB persistent index when chromadb is installed."""
    import chromadb
    from chromadb.utils import embedding_functions

    client = chromadb.PersistentClient(path=INDEX_DIR)
    emb_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="BAAI/bge-small-en-v1.5"
    )
    collection = client.get_or_create_collection(
        name="mutual_funds_faq",
        embedding_function=emb_fn,
    )

    kwargs = {}
    if scheme:
        kwargs["where"] = {"slug": scheme["slug"]}

    results = collection.query(
        query_texts=[query],
        n_results=6 if scheme else 5,
        **kwargs,
    )

    chunks = []
    if results and results.get("documents"):
        documents = results["documents"][0]
        metadatas = results["metadatas"][0]
        ids = results["ids"][0]
        distances = results.get("distances", [[0] * len(ids)])[0]

        for doc, meta, cid, dist in zip(documents, metadatas, ids, distances):
            chunks.append(
                {
                    "id": cid,
                    "text": doc,
                    "metadata": meta,
                    "distance": dist,
                }
            )

    if section:
        chunks.sort(key=lambda x: 0 if x["metadata"].get("section") == section else 1)

    return chunks


def retrieve_chunks(query: str, top_k: int = 3) -> list:
    """
    Retrieves relevant chunks for a query.
    Uses ChromaDB when available locally, and falls back to lightweight
    in-memory retrieval over all_chunks.json in serverless environments.
    """
    scheme = resolve_scheme(query)
    section = detect_section_intent(query)

    if os.path.exists(INDEX_DIR):
        try:
            return _retrieve_with_chromadb(query, scheme, section)
        except ImportError:
            pass

    return _retrieve_from_json(query, scheme, section, top_k)
