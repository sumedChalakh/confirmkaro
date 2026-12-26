import rag

QUESTIONS = [
    "What is the visit charge?",
    "Do you accept UPI?",
    "What appliances do you repair?",
    "What is the warranty on repairs?",
    "Can I reschedule my visit for free?",
    "How much will the repair cost?",
    "AC repair ka total kharcha kitna hoga?",
    "विजिट चार्ज कितना है?",
    "Timings kya hain aapke?",
]

for q in QUESTIONS:
    res = rag.answer(q)
    print(f"Q: {q}")
    print(f"   found={res['found']} | needs_human={res.get('needs_human')} | source={res['source']} | answer={res['answer']}\n")
