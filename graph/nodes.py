from datetime import date
import psycopg
import config
import db
import extract
import rag

CALL_PROMPT = "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."
DETAIL_PROMPT = "Please share the appliance problem, a nearby landmark, and your preferred time slot."
SAFETY_MSG = "Please stop using the appliance immediately, switch it off, and unplug it if safe. A human agent is taking over."
DND_MSG = "Understood. We have marked Do Not Call and will not call again. A team member will review your visit."


def _ask(state, text):
    transcript = list(state.get("transcript", []))
    transcript.append({"role": "agent", "text": text})
    inputs = list(state.get("inputs", []))
    if inputs:
        reply = inputs.pop(0)
    elif state.get("interactive"):
        print(f"Agent: {text}")
        reply = input("You: ")
    else:
        reply = ""
    transcript.append({"role": "customer", "text": reply})
    return reply.strip(), inputs, transcript


def _err(state, node_name, err):
    path = list(state.get("path", [])) + [node_name]
    return {
        "path": path,
        "error": f"{node_name}: {err}",
        "needs_human": True,
        "reason": f"Node error in {node_name}",
        "next_node": "handoff",
    }


def _check_and_book_slot(state, details, slot, day):
    vid = state["visit_id"]
    cur_slot = state.get("current_slot", "")
    problem = details.get("problem")
    landmark = details.get("landmark")

    if slot == cur_slot:
        db.update_visit(vid, status="confirmed", problem=problem, landmark=landmark)
        return {
            "decision": "confirmed",
            "reason": f"Customer confirmed slot {slot}",
            "next_node": "decide",
        }

    try:
        booked = db.move_slot(vid, day, slot, reason=f"Customer chose {slot}")
    except psycopg.errors.UniqueViolation:
        booked = None

    if booked:
        db.update_visit(vid, status="reschedule", problem=problem, landmark=landmark, slot=slot)
        return {
            "current_slot": slot,
            "decision": "rescheduled",
            "reason": f"Moved to slot {slot}",
            "next_node": "decide",
        }

    free = db.get_free_slots(day)
    tries = state.get("slot_tries", 0)
    if tries < 2 and free:
        return {
            "free_slots": free,
            "slot_tries": tries + 1,
            "prompt_override": f"Slot {slot} is full. Available slots are: {', '.join(free)}. Which works?",
            "next_node": "detail",
        }
    return {
        "free_slots": free,
        "needs_human": True,
        "reason": f"Slot {slot} full; no alternate chosen",
        "next_node": "handoff",
    }


def call_node(state):
    try:
        path = list(state.get("path", [])) + ["call"]
        vid = state["visit_id"]
        cid = state["customer_id"]
        day = date.fromisoformat(state["visit_date"])

        if state.get("do_not_call"):
            db.save_call(vid, cid, "", "", "skipped_dnd", 0)
            return {
                "path": path,
                "call_status": "skipped_dnd",
                "decision": "skipped_dnd",
                "reason": "Customer marked do_not_call; skipped",
                "next_node": "end",
            }

        retries = state.get("retries", 0) + 1
        prompt = CALL_PROMPT if retries == 1 else f"Sorry, I didn't catch that. {CALL_PROMPT}"
        reply, inputs, transcript = _ask(state, prompt)

        kw_urg, kw_dnd = extract.kw_flags(reply)
        if kw_dnd:
            db.set_dnd(cid, True)
        if kw_urg:
            db.save_call(vid, cid, "", reply, "urgent", retries)
            transcript.append({"role": "agent", "text": SAFETY_MSG})
            return {
                "path": path, "inputs": inputs, "transcript": transcript,
                "retries": retries, "do_not_call": kw_dnd or state.get("do_not_call", False),
                "call_status": "urgent", "needs_human": True,
                "reason": "Urgent safety issue at keypad step",
                "next_node": "handoff",
            }
        if kw_dnd:
            db.save_call(vid, cid, "", reply, "dnd", retries)
            transcript.append({"role": "agent", "text": DND_MSG})
            return {
                "path": path, "inputs": inputs, "transcript": transcript,
                "retries": retries, "do_not_call": True, "call_status": "dnd",
                "needs_human": True, "reason": "Customer requested do_not_call",
                "next_node": "handoff",
            }

        if reply == "1":
            db.save_call(vid, cid, "1", reply, "confirmed", retries)
            transcript.append({"role": "agent", "text": "Great, let me confirm a few quick details."})
            return {
                "path": path, "inputs": inputs, "transcript": transcript,
                "retries": retries, "call_status": "confirmed", "next_node": "detail",
            }

        if reply == "2":
            db.save_call(vid, cid, "2", reply, "cancelled", retries)
            db.update_visit(vid, status="cancelled")
            db.set_schedule_status(vid, day, "cancelled", "Customer pressed 2 to cancel")
            transcript.append({"role": "agent", "text": "Your visit has been cancelled."})
            return {
                "path": path, "inputs": inputs, "transcript": transcript,
                "retries": retries, "call_status": "cancelled",
                "decision": "cancelled", "reason": "Customer cancelled via key 2",
                "next_node": "decide",
            }

        if reply == "3":
            db.save_call(vid, cid, "3", reply, "reschedule", retries)
            transcript.append({"role": "agent", "text": "Sure, let's reschedule your visit."})
            return {
                "path": path, "inputs": inputs, "transcript": transcript,
                "retries": retries, "call_status": "reschedule", "next_node": "detail",
            }

        if reply == "" or reply.lower() == "no_answer":
            db.save_call(vid, cid, "", reply, "no_answer", retries)
            if retries < config.MAX_RETRIES:
                return {
                    "path": path, "inputs": inputs, "transcript": transcript,
                    "retries": retries, "call_status": "no_answer", "next_node": "call",
                }
            db.update_visit(vid, status="held", needs_human=True)
            db.set_schedule_status(vid, day, "held", "No answer after retries; slot held")
            return {
                "path": path, "inputs": inputs, "transcript": transcript,
                "retries": retries, "call_status": "no_answer",
                "needs_human": True, "reason": "No answer after max retries; slot held",
                "next_node": "handoff",
            }

        db.save_call(vid, cid, reply[:10], reply, "wrong_key", retries)
        if retries < config.MAX_RETRIES:
            return {
                "path": path, "inputs": inputs, "transcript": transcript,
                "retries": retries, "call_status": "wrong_key", "next_node": "call",
            }
        return {
            "path": path, "inputs": inputs, "transcript": transcript,
            "retries": retries, "call_status": "wrong_key",
            "needs_human": True, "reason": f"Invalid key '{reply}' after max retries",
            "next_node": "handoff",
        }
    except Exception as err:
        return _err(state, "call", err)


def detail_node(state):
    try:
        path = list(state.get("path", [])) + ["detail"]
        vid = state["visit_id"]
        cid = state["customer_id"]
        day = date.fromisoformat(state["visit_date"])

        # Returning from rag node: continue normal slot checks without re-asking
        if state.get("rag_done") and state.get("details"):
            details = state["details"]
            slot = details.get("slot") or state.get("current_slot")
            if details.get("unclear") and not details.get("slot"):
                slot = None
            out = {"path": path, "rag_done": False}
            if slot:
                out.update(_check_and_book_slot(state, details, slot, day))
                return out
            if state.get("clarify_count", 0) < 1:
                out.update({
                    "clarify_count": 1,
                    "prompt_override": f"Which exact slot works? Options: {', '.join(config.SLOTS)}.",
                    "next_node": "detail",
                })
                return out
            out.update({"needs_human": True, "reason": "Slot still unclear", "next_node": "handoff"})
            return out

        prompt = state.get("prompt_override") or DETAIL_PROMPT
        reply, inputs, transcript = _ask(state, prompt)
        details = extract.extract(reply)
        db.save_extraction(vid, cid, details)

        base = {
            "path": path, "inputs": inputs, "transcript": transcript,
            "details": details, "prompt_override": "",
        }

        # 1. Always persist do_not_call even if urgent is also true
        if details.get("do_not_call"):
            db.set_dnd(cid, True)
            base["do_not_call"] = True

        # 2. Urgent safety escalation
        if details.get("urgent"):
            transcript.append({"role": "agent", "text": SAFETY_MSG})
            base.update({
                "needs_human": True,
                "reason": "Urgent safety issue (burning/smoke/sparks/shock)",
                "next_node": "handoff",
            })
            return base

        # 3. DND: do not auto-cancel; human checks the visit
        if details.get("do_not_call"):
            transcript.append({"role": "agent", "text": DND_MSG})
            base.update({
                "needs_human": True,
                "reason": "Customer requested do_not_call; human checks visit",
                "next_node": "handoff",
            })
            return base

        # 3b. LLM unavailable after retries
        if details.get("llm_error"):
            base.update({
                "needs_human": True,
                "reason": "LLM unavailable",
                "next_node": "handoff",
            })
            return base

        # 4. Pressed 1 then "I will not be home"
        if state.get("not_home_asked"):
            if details.get("intent") == "cancel":
                db.update_visit(vid, status="cancelled")
                db.set_schedule_status(vid, day, "cancelled", "Customer not home; chose cancel")
                base.update({
                    "decision": "cancelled",
                    "reason": "Not home; customer chose cancel",
                    "next_node": "decide",
                })
                return base
            if details.get("intent") == "reschedule" or details.get("slot"):
                if details.get("slot"):
                    base.update(_check_and_book_slot(state, details, details["slot"], day))
                    return base
                tries = state.get("not_home_slot_tries", 0)
                if tries < 1:
                    base.update({
                        "not_home_slot_tries": tries + 1,
                        "prompt_override": f"Sure. Which slot works? Options: {', '.join(config.SLOTS)}.",
                        "next_node": "detail",
                    })
                    return base
                base.update({
                    "needs_human": True,
                    "reason": "Not home reschedule; slot not provided after retry",
                    "next_node": "handoff",
                })
                return base
            base.update({
                "needs_human": True,
                "reason": "Not home; cancel/reschedule answer unclear",
                "next_node": "handoff",
            })
            return base

        if details.get("not_home"):
            base.update({
                "not_home_asked": True,
                "prompt_override": "Would you like to cancel or reschedule the visit?",
                "next_node": "detail",
            })
            return base

        # 5. Customer question -> rag node, then continue normal slot checks
        if details.get("question") and not state.get("rag_done"):
            base.update({"pending_question": details["question"], "next_node": "rag"})
            return base

        # 6. Slot clarity & availability check during call
        slot = details.get("slot")
        if not slot or details.get("unclear"):
            if state.get("clarify_count", 0) < 1:
                base.update({
                    "clarify_count": 1,
                    "prompt_override": f"Could you pick an exact slot? Options: {', '.join(config.SLOTS)}.",
                    "next_node": "detail",
                })
                return base
            base.update({
                "needs_human": True,
                "reason": "Preferred time remained unclear after clarifying question",
                "next_node": "handoff",
            })
            return base

        base.update(_check_and_book_slot(state, details, slot, day))
        return base
    except Exception as err:
        return _err(state, "detail", err)


def rag_node(state):
    try:
        path = list(state.get("path", [])) + ["rag"]
        q = state.get("pending_question", "")
        res = rag.answer(q)
        transcript = list(state.get("transcript", []))
        transcript.append({"role": "agent", "text": res["answer"]})
        out = {
            "path": path, "transcript": transcript,
            "rag_result": res, "rag_done": True, "next_node": "detail",
        }
        if not res["found"] or res.get("needs_human"):
            db.save_decision(
                state["visit_id"], state["customer_id"],
                "human_ticket", f"Unknown question: {q}",
                needs_human=True, meta={"question": q},
            )
            out["human_ticket"] = True
        return out
    except Exception as err:
        return _err(state, "rag", err)


def decide_node(state):
    """Logs individual call outcome and transcript before the day graph's batch decide node."""
    try:
        path = list(state.get("path", [])) + ["decide"]
        decision = state.get("decision", "confirmed")
        reason = state.get("reason", "Call completed")
        db.save_transcript(state["visit_id"], state["customer_id"], state.get("transcript", []))
        db.save_decision(
            state["visit_id"], state["customer_id"],
            decision, reason, needs_human=False,
        )
        return {"path": path, "decision": decision, "reason": reason, "next_node": "end"}
    except Exception as err:
        return _err(state, "decide", err)


def handoff_node(state):
    try:
        path = list(state.get("path", [])) + ["handoff"]
        reason = state.get("reason", "Escalated to human")
        db.update_visit(state["visit_id"], needs_human=True)
        db.save_transcript(state["visit_id"], state["customer_id"], state.get("transcript", []))
        db.save_decision(
            state["visit_id"], state["customer_id"],
            "handoff", reason, needs_human=True,
        )
        return {"path": path, "needs_human": True, "decision": "handoff", "reason": reason, "next_node": "end"}
    except Exception as err:
        return {"path": list(state.get("path", [])) + ["handoff"], "error": str(err), "next_node": "end"}
