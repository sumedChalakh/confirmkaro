import os
from datetime import date, timedelta
from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "")
EMBED_MODEL = os.getenv("EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
RAG_K = int(os.getenv("RAG_K", "3"))

PG_URL = os.getenv("PG_URL", "")
MONGO_URL = os.getenv("MONGO_URL", "")
MONGO_DB = os.getenv("MONGO_DB", "confirmkaro")

SLOTS = [s.strip() for s in os.getenv("SLOTS", "09-11,11-13,14-16,16-18").split(",") if s.strip()]
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "2"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "4"))
LLM_MAX_WAIT = float(os.getenv("LLM_MAX_WAIT", "15"))
DAY_CALL_DELAY = float(os.getenv("DAY_CALL_DELAY", "1.5"))


def tomorrow() -> date:
    return date.today() + timedelta(days=1)
