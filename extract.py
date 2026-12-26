import re
import time
from typing import Literal, Optional
from pydantic import BaseModel, Field
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq
import config

URGENT_KW = (
    "burning smell", "burning", "smoke", "spark", "sparks", "electric shock",
    "shock", "fire", "short circuit", "jalne ki badboo", "dhuan", "dhuwa",
    "chingari", "current lag", "जलने", "धुआं", "चिंगारी", "करंट",
)

DND_KW = (
    "do not call", "don't call", "dont call", "stop calling", "no more calls",
    "never call", "mat call karo", "call mat karo", "call mat karna",
    "dobara call mat", "dubara call mat", "phone mat karo",
    "कॉल मत", "फोन मत", "दोबारा कॉल मत",
)


class Detail(BaseModel):
    intent: Literal["confirm", "cancel", "reschedule", "none"] = "none"
    problem: Optional[str] = None
    landmark: Optional[str] = None
    slot: Optional[str] = Field(default=None, description="Exact slot from allowed slots, or null")
    slot_text: Optional[str] = None
    not_home: bool = False
    unclear: bool = False
    urgent: bool = False
    do_not_call: bool = False
    question: Optional[str] = None
    lang: Literal["en", "hi", "hinglish"] = "en"
    llm_error: bool = False


PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "Extract structured details from a home appliance repair customer reply.\n"
        "Allowed slots: {slots}.\n"
        "Rules:\n"
        "- Never guess. Use null for missing fields.\n"
        "- Map a time phrase to an allowed slot ONLY if it is specific and clear. "
        "Vague phrases like 'after lunch, maybe' or 'evening sometime' -> slot=null, unclear=true.\n"
        "- If the customer says they will not be home, set not_home=true.\n"
        "- If the reply mentions burning smell, smoke, sparks, or electric shock, set urgent=true.\n"
        "- If the customer asks not to be called again (English/Hindi/Hinglish), set do_not_call=true.\n"
        "- If the customer asks a question (e.g. price, cost, warranty, timings, payment), put it in question.\n"
        "- Set lang to 'en', 'hi', or 'hinglish'.",
    ),
    ("human", "{text}"),
])


def kw_flags(text: str) -> tuple[bool, bool]:
    low = text.lower()
    urg = any(k in low for k in URGENT_KW)
    dnd = any(k in low for k in DND_KW)
    return urg, dnd


def log_err(source: str, err: Exception):
    msg = str(err)
    if config.GROQ_API_KEY:
        msg = msg.replace(config.GROQ_API_KEY, "***")
    print(f"[{source} error] {type(err).__name__}: {msg}")


def retry_wait(err: Exception, attempt: int) -> float:
    wait = float(attempt + 1)
    resp = getattr(err, "response", None)
    if resp is not None:
        hdr = getattr(resp, "headers", {}).get("retry-after")
        if hdr:
            try:
                wait = float(hdr)
            except ValueError:
                pass
    match = re.search(r"try again in\s*([\d.]+)\s*s", str(err), re.I)
    if match:
        wait = max(wait, float(match.group(1)))
    return min(wait, config.LLM_MAX_WAIT)


def extract(text: str) -> dict:
    kw_urg, kw_dnd = kw_flags(text)
    slots_str = ", ".join(config.SLOTS)
    fallback = Detail(unclear=True, urgent=kw_urg, do_not_call=kw_dnd, llm_error=True)

    for attempt in range(config.LLM_MAX_RETRIES):
        try:
            llm = ChatGroq(
                api_key=config.GROQ_API_KEY,
                model=config.GROQ_MODEL,
                temperature=0,
            ).with_structured_output(Detail)
            res = (PROMPT | llm).invoke({"slots": slots_str, "text": text})
            res.urgent = res.urgent or kw_urg
            res.do_not_call = res.do_not_call or kw_dnd
            res.llm_error = False
            if res.slot and res.slot not in config.SLOTS:
                res.slot = None
                res.unclear = True
            return res.model_dump()
        except Exception as err:
            log_err("extract", err)
            msg = str(err).lower()
            if ("429" in msg or "rate limit" in msg) and attempt < config.LLM_MAX_RETRIES - 1:
                time.sleep(retry_wait(err, attempt))
                continue
            return fallback.model_dump()

    return fallback.model_dump()
