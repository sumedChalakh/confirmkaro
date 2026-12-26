from pathlib import Path
from pydantic import BaseModel, Field
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_groq import ChatGroq
import config

DATA_DIR = Path(__file__).parent / "data"
INDEX_DIR = Path(__file__).parent / "faiss_index"


class RagAnswer(BaseModel):
    found: bool = Field(description="True only if the answer is explicitly in the context")
    answer: str = Field(description="Short reply in the customer's language (English, Hindi, or Hinglish)")
    source: str = Field(description="Source filename if found, else empty string")


PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "You are a support assistant for a home appliance repair service.\n"
        "Answer ONLY using the provided context. Never guess prices or repair costs.\n"
        "If the context does not directly answer the question, or asks for a final repair cost, "
        "set found=false, source='', and say you do not know and that a team member will reply.\n"
        "Reply in the same language as the question (English, Hindi, or Hinglish).",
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
        "answer": "I don't know the answer to that. A team member will reply shortly.",
        "source": "",
    }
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
        if not res.found:
            return {"found": False, "answer": res.answer or fallback["answer"], "source": ""}
        return res.model_dump()
    except Exception:
        return fallback
