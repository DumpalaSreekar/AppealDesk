# AppealDesk — demo video script

**Length target:** 3:00–3:45 (limit 2–5 min). **Screen recording with voiceover**, 1080p minimum. Add a short webcam "Hi, I'm …" if you can.

**Before you record**
- Start the app: `uvicorn app.main:app --host 0.0.0.0 --port 3000`. Open `http://localhost:3000`.
- Click **Reset demo** in the footer so the inbox shows 5 open denials and 0 recovered.
- Increase browser zoom (110–125%) and terminal font size. Close notifications and extra tabs.

**Five title ideas**
1. Our AI agent forgot which insurance appeals won — until we gave it memory
2. I gave an insurance appeals agent a memory. It learned which arguments get paid.
3. Memory that counts: an appeals agent that learns from claim outcomes
4. The appeal letter was fine. The memory was missing.
5. How Hindsight turned a generic appeal letter into a 3-of-4 win record

---

## 0:00–0:30 — Intro

**[SCREEN: the app open, memory ON, Meera Rao's denial, playbook visible]**

"Hi, we're Team 7. This is AppealDesk. It helps a small clinic write insurance appeal letters — and it remembers which arguments actually get claims paid.

Under the hood it's a FastAPI app, Hindsight for memory, and Groq's gpt-oss-120b for the writing. The interesting part is what happens before the model writes a single word."

## 0:30–1:00 — The problem: no memory

**[SCREEN: click the memory switch to turn it OFF. Wait for the generic draft.]**

"Meet Meera Rao's claim. Niva Bupa denied ₹31,500 because session notes were not attached.

With memory OFF, the same model writes this: 'We request you to kindly review the denial and reconsider the decision.' Invoice and policy copy attached. Polite, generic, and very likely to fail.

The clinic has appealed claims like this before. The agent has no idea."

## 1:00–2:10 — Demo: recall and playbook

**[SCREEN: toggle memory ON. Playbook appears.]**

"Now memory ON. Hindsight recalls three past appeals for the same payer and reason: two paid, one rejected. Two of three.

The playbook says: attach session notes signed by the therapist. That argument won twice and lost zero times. 'Promise notes later' lost once, so it's marked as a dead end.

**[SCREEN: point at the 'Attach these' chips, then the memory panel on the right.]**

Each past appeal is one document in the clinic's own bank, `nova-clinic-hyderabad`. Recall filters on two tags — payer and denial reason — with strict matching.

**[SCREEN: hover the remembered facts in the memory panel, scroll to the draft letter.]**

Every recalled fact comes back with metadata: the outcome, the argument, the documents. The app groups them by appeal and counts wins and losses. Code picks the main argument and the documents. Groq only writes the letter from that plan.

Notice the draft says the clinic's similar appeals were paid in two of three cases — and it lists the exact papers that worked."

## 2:10–2:50 — Demo: closing the loop

**[SCREEN: click "Mark as paid · ₹31,500". Wait for the page to update.]**

"Here's the part I like most. The payer pays. I mark the appeal paid. The result is written back into the same bank as a new memory — with the argument and documents used.

Look at the playbook now: three of four paid. Seventy-five percent. The memory panel lists today's appeal first. The recovered total shows ₹31,500.

The next denial from this payer starts from that better record. That's not a lookup table — it's a feedback loop."

**[SCREEN: optional — click denial 5, Lakshmi Devi, Niva Bupa late filing, and point at the fallback note.]**

"And when memory has cases but no win on record, the agent says so. It marks its main argument as a fresh, unproven approach instead of inventing a pattern."

## 2:50–3:20 — Takeaway

**[SCREEN: back on the playbook for Meera Rao's denial, then on the draft.]**

"The surprise for me: we stopped asking the model to remember, and asked memory to count. Putting the countable fields in Hindsight's metadata made the agent's advice checkable. One appeal, one outcome, one more data point.

The letter is never auto-sent. A human reviews it and owns the submission. All names and amounts in this video are fictional.

Code and setup steps are in the repo: https://github.com/DumpalaSreekar/AppealDesk. Hindsight is open source at github.com/vectorize-io/hindsight. Thanks for watching."

---

## Optional extras (if they fit)

- **End screen:** repo link + "Hindsight: github.com/vectorize-io/hindsight". 
- **Tooling mention (only if true):** record a 10-second shot of Band Desktop open with this repo and say how you used it. Keep it under 20 seconds.

## YouTube upload

- Visibility: **Public** (not unlisted, not Google Drive).
- Title: pick one of the five. Keep it about the project.
- Description: 2–3 sentences about the project + repo link + Hindsight link (https://github.com/vectorize-io/hindsight) + "All names, claims and amounts are fictional."
- Thumbnail prompt for Google Nano Banana (attach a team photo, 16:9):

> A bold YouTube thumbnail in 16:9. Split composition: on the left, a stressed billing clerk at a small clinic desk with a tall stack of insurance letters stamped "REJECTED"; on the right, a calm, bright desk with a single clean appeal letter and a glowing green "PAID ₹31,500" badge. Deep green and warm cream palette, cinematic lighting, high contrast, strong focal point, one team member's face on the right looking confident. Leave clean space at the top for a large short title. No brand logos.

Add the title text in an editor afterwards if the generated words are wrong. AI images often misspell text.
