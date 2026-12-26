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


def extract(text: str) -> dict:
    kw_urg, kw_dnd = kw_flags(text)
    slots_str = ", ".join(config.SLOTS)
    fallback = Detail(unclear=True, urgent=kw_urg, do_not_call=kw_dnd)

    for attempt in range(3):
        try:
            llm = ChatGroq(
                api_key=config.GROQ_API_KEY,
                model=config.GROQ_MODEL,
                temperature=0,
            ).with_structured_output(Detail)
            res = (PROMPT | llm).invoke({"slots": slots_str, "text": text})
            res.urgent = res.urgent or kw_urg
            res.do_not_call = res.do_not_call or kw_dnd
            if res.slot and res.slot not in config.SLOTS:
                res.slot = None
                res.unclear = True
            return res.model_dump()
        except Exception as err:
            msg = str(err).lower()
            if ("429" in msg or "rate limit" in msg) and attempt < 2:
                time.sleep(attempt + 1)
                continue
            return fallback.model_dump()

    return fallback.model_dump()
