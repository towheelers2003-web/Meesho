# Phase 11 test report: AI Business Manager

Date: 2026-12-31. The real Gemini service was NOT called in any test (no key in the test sandbox). A fake AI was used.

## Built
- `api/manager_mgr.py`, endpoints GET `/manager/summary`, GET `/manager/explain`, POST `/manager/ask`.
- Screen: More > "AI Manager" (today's summary, alerts, suggestions, "information missing", explain buttons, chat with quick questions).
- Daily summary, alerts and suggestions are RULE-BASED (no AI). Each suggestion shows the fact it rests on.
- Alerts cover: low and out-of-stock sizes, rejected/blocked/pending catalogs, overdue and due-soon dispatch, returns waiting for
  inspection, orders with no payment after 15 days.
- Chat: server sends the AI only a FACTS block read from the seller's data plus strict rules. The reply is then checked: every number
  must appear in the facts or the question. If not, the AI text is dropped and the rule-based summary is shown with a reason.
- A section that cannot be read is listed as "unavailable" and shown to the seller.
- Key stays on the server (GEMINI_API_KEY on Render). Customer personal data is never stored, so never sent.

## Results
- Python suite: 189 tests pass (18 new).
- Real bug found by tests and fixed: "1,200" was read as two numbers, which would have blocked correct answers.
- Mutation check: number verification switched off -> test fails (then restored).
- JSX syntax check: clean.

## Not tested
- Real Gemini answers: wording quality, whether it follows the rules, Hinglish quality, the current model name on Render.
- The check catches invented NUMBERS only. It cannot catch a wrong sentence that uses correct numbers, so the AI text can still
  be misleading in words. The rule-based summary has no such risk.
- Screen on a real iPhone; live calls with a signed-in user.
- Chat history is kept only on screen, not stored.
