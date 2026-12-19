# Our appeals agent forgot which arguments won. Hindsight fixed it

The first appeal letter our agent wrote was polite, correct, and useless.

Niva Bupa had denied a ₹31,500 physiotherapy claim from Nova Clinic, a small clinic in Hyderabad, because session notes were not attached. The letter asked the payer to reconsider and listed two enclosures: the invoice and the policy copy. Nothing in it was false. Nothing in it was likely to get the claim paid either.

The billing team already knew what was missing. Two months earlier, the same payer had paid nearly the same claim after the clinic attached therapist-signed session notes for each visit. Another appeal failed when the clinic promised to send the notes later. That history lived in a folder and in the memory of one busy staff member, not in the agent.

AppealDesk moves that memory into the agent. It reads a denied claim, recalls similar past appeals from the clinic's memory bank in Hindsight, turns them into a win/loss playbook, and drafts the appeal. When the payer responds, the result goes back into memory.

## What the system does and how it hangs together

The workflow is narrow on purpose: one denial in, one appeal letter and a document checklist out.

- **Hindsight Cloud** holds the clinic's appeal history. One bank per clinic: `nova-clinic-hyderabad`. Every past appeal is one memory document.
- A small **FastAPI** server owns the loop: recall, count, plan, write, retain.
- **Groq** (`openai/gpt-oss-120b`) writes the letter. It does not pick the strategy.
- A plain browser page shows the denial inbox, a **Hindsight memory** switch, the playbook, the letter, the recalled memories, and two buttons to close the loop: **Mark as paid** and **Mark as rejected**.

The switch matters. Memory OFF runs the same model on the same denial with no recall. Memory ON runs it with the clinic's history. Toggling it is the fastest way to see what memory is doing.

## Why recall alone was not enough

The obvious version is "RAG over old tickets": embed past appeals, pull the nearest ones, and hand them to the model to write a nicer letter. That misses the point. The billing team does not need similar text. It needs a decision:

- Which argument gets this payer to pay?
- Which papers must be attached?
- Which approach already failed, so we stop repeating it?

Five past appeals do not answer those questions by themselves. You need counts. And an LLM counting rows in a prompt is a bad idea.

So the memory had to be both readable and countable. Hindsight made that straightforward: `retain` accepts metadata and tags, and every recalled memory brings them back.

## Put the countable parts in metadata

Each appeal is stored as a natural-language document, with a context line, tags, and metadata:

```python
# app/data.py (past appeal -> memory document)
"context": f"Past appeal {a['id']} | {payer} | {a['reason_key']} | {a['outcome']}",
"tags": ["past-appeal", f"payer:{a['payer_key']}", f"reason:{a['reason_key']}", f"outcome:{a['outcome']}"],
"metadata": {
    "source": "past", "case_id": a["id"],
    "payer_key": a["payer_key"], "reason_key": a["reason_key"],
    "outcome": a["outcome"], "paid_amount": str(a["paid_amount"]),
    "argument_keys": a["argument_key"], "doc_keys": ",".join(a["doc_keys"]),
    "service": a["service"], "appeal_date": a["appeal_date"],
},
```

The bank also gets a tag filter. Recall asks only for memories that carry both the payer tag and the denial-reason tag, with strict matching, so untagged memories and other topics stay out:

```python
# app/agent.py
raw = store.recall(bank, query,
                   tags=[f"payer:{payer_key}", f"reason:{reason_key}"],
                   tags_match="all_strict", max_tokens=8192, budget="high")
```

Hindsight can split one document into several extracted facts. That is fine here: each fact carries the document's metadata, so the app groups recalled facts by `case_id`, filters by payer and reason, and counts:

```python
# app/agent.py (playbook)
for c in cases:
    won = c["outcome"] == "paid"
    for k in c["argument_keys"]:
        a = arg_stats.setdefault(k, {"key": k, "wins": 0, "losses": 0, "total": 0})
        a["wins" if won else "losses"] += 1
```

Arguments with a paid win become "What wins". Arguments with losses and zero wins become "Dead ends". Documents are ranked by how often they appear in paid appeals that used the winning argument.

The model then receives a plan chosen by code: the main argument, the documents, the record, and the recalled cases as background. Its only job is prose. Giving it a plan works far better than asking it to "use last time's result".

## The loop: outcomes go back into memory

Writing the letter is half the job. The other half is what happens after the payer replies.

When the billing team clicks **Mark as paid**, the server recalls for that denial again, picks the current plan, and retains the result as a new memory document: `document_id="live-D-201"`, `source=live`, the argument and documents used, and the amount paid. Rejected appeals are retained the same way.

This is the difference between memory as a lookup table and memory as a feedback loop: the ranking of arguments changes every time a real appeal closes.

## The walkthrough

Screenshots from the running app:

![Memory ON: the playbook and the draft](files/appealdesk-desktop.png)

**Memory ON.** Meera Rao's Niva Bupa denial (`NB-8841-26`, ₹31,500, "session notes not attached"). Hindsight recall returns three past appeals for the same payer and reason: two paid, one rejected. The playbook says attach therapist-signed session notes — **2 of 3 paid** — and lists "Promise notes later" as a dead end. The draft cites the clinic's record on similar appeals and lists four documents.

![Memory OFF: the same model, no recall](files/appealdesk-memory-off.png)

**Memory OFF.** Same model, same denial, no recall. The letter is a generic request for reconsideration with invoice and policy copy. This is the before/after. It is also the honest baseline: most appeal letters written in a hurry look exactly like this.

![After marking the appeal paid, the playbook changes](files/appealdesk-after-paid.png)

**After clicking "Mark as paid".** The outcome is retained as a live memory. The playbook now reads **3 of 4 paid, 75%**, the memory panel lists `D-201` first, and recovered money shows ₹31,500. **Reset demo** clears the session and reloads the seeded past appeals.

## Where the system refuses to guess

Two edge cases taught us more than the happy path.

**No wins on record.** ICICI Lombard denied one sample claim for late filing. The bank has two past appeals for that payer and reason, and both were rejected. The agent does not pretend otherwise. It falls back to the known good approach for late filing — proof of a portal outage — and labels it "Fresh approach (unproven)" in the UI and prompt. A rejected attempt becomes another data point, not a fake success.

**No past appeals at all.** With an empty bank, the playbook card says there is nothing to learn from. The letter still goes out, but nothing is dressed up as a winning pattern.

## Lessons I would carry to the next agent

1. **Store what you need to count.** Prose is for the model; metadata is for the logic. One document carries both.
2. **Make the model execute a plan, not pick one.** Code chooses the argument from the record; the LLM only writes. The result is more consistent and far easier to test.
3. **Close the loop with outcomes.** One result typed by a human beats a hundred more historical documents.
4. **Let memory report a loss.** "This failed here" is often more useful than another success story, and the easiest thing to lose in a naive RAG setup.
5. **Keep a switch.** Memory on/off is a debugging tool and a trust feature for the user.

## Limitations

The current bank is a synthetic history built for the walkthrough, and ingestion reads structured claim records rather than scanned payer letters. The app has no login and assumes one clinic; production needs per-clinic accounts and the bank boundary enforced server-side. Health claims are sensitive, so encryption, audit logs and a processing agreement belong in the deployment. The letter is never auto-sent: a human reviews it and owns the submission.

None of these are reasons to keep memory in a side folder. They are the work between a working agent and one a clinic can trust.

## Memory that counts

Agent memory is usually described as "remembering the conversation". For this workflow, the better framing is accounting: every appeal closes with a number, and the next decision reads that number. [Hindsight agent memory](https://github.com/vectorize-io/hindsight) gave us banks, tags, metadata, and recall that returns the unit we already think in — one appeal, one outcome. For more, read the [Hindsight documentation](https://hindsight.vectorize.io/) and Vectorize's [what is agent memory](https://vectorize.io/what-is-agent-memory) overview.

The code is on GitHub: [AppealDesk](https://github.com/DumpalaSreekar/AppealDesk).
