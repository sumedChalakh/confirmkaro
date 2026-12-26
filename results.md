# Test Results (11 Cases)

| Case | Customer Input | Node Path | DB Status | Human | Reason | Result |
|---|---|---|---|---|---|---|
| 1. Presses 7 | '7'; '7' | `call -> call -> handoff` | `booked` | yes | Invalid key '7' after max retries | **PASS** |
| 2. No answer | ''; '' | `call -> call -> handoff` | `held` | yes | No answer after max retries; slot held | **PASS** |
| 3. Not home after pressing 1 | '1'; 'Actually, I will not be home.'; 'cancel' | `call -> detail -> detail -> decide` | `cancelled` | no | Not home; customer chose cancel | **PASS** |
| 4. Vague time after lunch | '1'; 'Come sometime after lunch, maybe.'; 'Sometime later maybe.' | `call -> detail -> detail -> handoff` | `booked` | yes | Preferred time remained unclear after clarifying question | **PASS** |
| 5. Full slot 09-11 | '3'; 'Move to 09-11, fridge leaking, near Mall.'; '14-16 works, fridge leaking, near Mall.' | `call -> detail -> detail -> decide` | `reschedule` | no | Moved to slot 14-16 | **PASS** |
| 6. Burning smell | '1'; 'There is a burning smell from my RO!' | `call -> detail -> handoff` | `booked` | yes | Urgent safety issue (burning/smoke/sparks/shock) | **PASS** |
| 7. Unknown repair cost | '1'; '14-16 works, AC gas refill, near DLF. How much will the repair cost?' | `call -> detail -> rag -> detail -> decide` | `confirmed` | yes | Customer confirmed slot 14-16 | **PASS** |
| 8. Do not call me again | '1'; 'Do not call me again.' | `call -> detail -> handoff` | `booked` | yes | Customer requested do_not_call; human checks visit | **PASS** |
| 9. Waitlist no reply | visit 2 cancels; waitlist_replies=[] | `call -> decide -> decide(batch)` | `cancelled` | no | No waitlist reply -> slot NOT booked | **PASS** |
| 10. Not home reschedule retry limit | '1'; 'Actually, I will not be home.'; 'reschedule please'; 'reschedule please' | `call -> detail -> detail -> detail -> handoff` | `booked` | yes | Not home reschedule; slot not provided after retry | **PASS** |
| 11. Urgent + DND at keypad step | 'There is a burning smell, do not call me again!' | `call -> handoff` | `booked` | yes | Urgent safety issue at keypad step | **PASS** |
