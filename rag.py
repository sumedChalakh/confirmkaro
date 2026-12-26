import time
from pathlib import Path
from pydantic import BaseModel, Field
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_groq import ChatGroq
import config
import extract

DATA_DIR = Path(__file__).parent / "data"
INDEX_DIR = Path(__file__).parent / "faiss_index"


class RagAnswer(BaseModel):
    found: bool = Field(description="True only if the exact answer is explicitly in the context")
    needs_human: bool = Field(default=False, description="True if not found OR if customer asks for exact/final repair cost or amount")
    answer: str = Field(description="Short reply in the customer's language (English, Hindi, or Hinglish)")
    source: str = Field(description="Source filename if found and needs_human is false, else empty string")


PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "You are a support assistant for a home appliance repair service.\n"
        "Answer ONLY using the provided context. Never guess prices or repair costs.\n"
        "Rules:\n"
        "- For visit/inspection charge questions (₹299), answer directly with found=true, needs_human=false, source='prices.md'.\n"
        "- If the customer asks for the exact or final repair cost/amount, even if the context explains how quoting works: "
        "set found=false, needs_human=true, source='', and say we cannot give the repair cost now and a team member will follow up. Never state a repair amount.\n"
        "- If the context does not directly answer the question: "
        "set found=false, needs_human=true, source='', and say you do not know and that a team member will reply.\n"
        "- Reply in the same language as the question (English, Hindi, or Hinglish).",
    ),
    ("human", "Context:\n{context}\n\nQuestion: {question}"),
])

_store = None


def load_chunks():
    docs = []
    for name in ("faq.md", "prices.md"):
        text = (DATA_DIR / name).read_text(encoding="utf-8")
        for part in text.split("## "):
            part = part.strip()
            if not part:
                continue
            docs.append(Document(page_content="## " + part, metadata={"source": name}))
    return docs


def get_store():
    global _store
    if _store is not None:
        return _store

    emb = HuggingFaceEmbeddings(model_name=config.EMBED_MODEL)
    if INDEX_DIR.exists():
        _store = FAISS.load_local(str(INDEX_DIR), emb, allow_dangerous_deserialization=True)
    else:
        docs = load_chunks()
        _store = FAISS.from_documents(docs, emb)
        _store.save_local(str(INDEX_DIR))
    return _store


def answer(question: str) -> dict:
    fallback = {
        "found": False,
        "needs_human": True,
        "answer": "I don't know the answer to that. A team member will reply shortly.",
        "source": "",
    }
    for attempt in range(config.LLM_MAX_RETRIES):
        try:
            docs = get_store().similarity_search(question, k=config.RAG_K)
            context = "\n\n".join(
                f"[{d.metadata.get('source', '')}]\n{d.page_content}" for d in docs
            )
            llm = ChatGroq(
                api_key=config.GROQ_API_KEY,
                model=config.GROQ_MODEL,
                temperature=0,
            ).with_structured_output(RagAnswer)
            res = (PROMPT | llm).invoke({"context": context, "question": question})
            if not res.found or res.needs_human:
                return {
                    "found": False,
                    "needs_human": True,
                    "answer": res.answer or fallback["answer"],
                    "source": "",
                }
            return res.model_dump()
        except Exception as err:
            extract.log_err("rag", err)
            msg = str(err).lower()
            if ("429" in msg or "rate limit" in msg) and attempt < config.LLM_MAX_RETRIES - 1:
                time.sleep(extract.retry_wait(err, attempt))
                continue
            return fallback
    return fallback
