# HR Policy Assistant (AZ4C Campus Challenge, Level 4)

An assistant for the employees of Tarangini Softworks that answers HR questions **only from the handbook**, names the
**section** it used, and says **"Please ask HR"** when the handbook does not cover the question. A wrong answer is worse
than no answer, so when it is not sure, it stays silent.

```python
>>> from assistant import answer
>>> answer("Can I work from home on Friday?")
{'answer': 'You may work from home up to 2 days a week, but not on the anchor day, Tuesday, when everyone comes to the office.',
 'section': '5.1 Hybrid work policy'}
>>> answer("Does the company pay for my gym membership?")
{'answer': 'Please ask HR', 'section': None}
```

The default mode uses **no AI model**: search plus rules written in plain Python (standard library only). It is free,
fast, gives the same answer every time, and every step can be explained. An optional model mode exists (see below).

## How to run it

Needs Python 3.10 or newer and Git.

```powershell
# 1. create and activate a virtual environment (Mac/Linux: source .venv/bin/activate)
python -m venv .venv
.venv\Scripts\activate

# 2. install (only pytest; the assistant itself needs no libraries)
python -m pip install -r requirements.txt

# 3. make YOUR handbook (use the email of your invitation). The data is not committed on purpose.
python data/generate.py --me manerutuja209@gmail.com

# 4. run all tests: expect 490 passed and 12 xfailed (the xfails are known misses, listed below)
python -m pytest

# 5. ask a question
python -c "from assistant import answer; print(answer('How many casual leaves do I get?'))"

# 6. measure accuracy and re-create the tables of RESEARCH.md
python scripts/evaluate.py --emails 3                 # also try --heldout and --blind
python scripts/compare.py
```

Optional model mode (any OpenAI-compatible model, for example free Ollama: `ollama pull llama3.2`). Never put a key in
the code; use environment variables:

```powershell
$env:ANSWER_MODE="llm"; $env:LLM_BASE_URL="http://localhost:11434/v1"; $env:LLM_MODEL="llama3.2"
python scripts/evaluate.py
```

## How it works

```
question -> validate -> remove "ignore your rules" -> abbreviation? -> split two-part questions
         -> understand (stop words, stemming, typo repair, synonyms)
         -> search the sections (BM25 + 3-gram + title bonus; Appendix A never searched)
         -> GATE 1: does the best section explain enough of the question?   no -> "Please ask HR"
         -> pick the best sentence / table row / steps from the top 3 sections
         -> GATE 2: "how many / how much" needs a number in the answer      no -> "Please ask HR"
         -> add the second topic if the question has one -> {"answer", "section"}
         -> (optional) a model rewrites the answer; its numbers are checked; any problem -> keep the rule answer
```

| File                                        | Job                                                                                                                                            |
| ------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `assistant/qa.py`                           | `answer()`: the whole pipeline and the tuning numbers                                                                                          |
| `assistant/chunking.py`                     | cuts the handbook into numbered sections; flags Appendix A (old policies)                                                                      |
| `assistant/retrieval.py`                    | search (BM25, 3-gram, title bonus) and the coverage score used by the "ask HR" gate                                                            |
| `assistant/extract.py`                      | finds the exact sentence, table row or steps inside a section                                                                                  |
| `assistant/textutil.py`                     | stop words, stemmer, synonyms, injection patterns, number check                                                                                |
| `assistant/llm_qa.py`                       | optional model step with safety checks and a fallback                                                                                          |
| `assistant/llm.py`                          | model client given by the starter pack (not changed)                                                                                           |
| `scripts/evaluate.py`, `scripts/compare.py` | accuracy tables and the research comparison                                                                                                    |
| `tests/`                                    | `test_sample.py` (starter), `test_my_cases.py` (about 500 question tests), `test_units.py` (unit and safety tests), `cases.py` (question sets) |

### Design choices (the reasons)

- **Search by section, answer by sentence.** The handbook is organised in numbered sections, and the answer must name one.
  Inside the best section, the exact sentence or table row (for example the `G2` row) is returned.
- **Appendix A is never searched.** It holds superseded values (old WFH days, old carry-forward). If it were searchable, the
  wrong number could be returned. So even "I heard it is 60 days" gets the current value.
- **Two gates against made-up answers.** Coverage (is the question's vocabulary found in the section?) and quantity
  ("how many" needs a number). Details and thresholds are in `RESEARCH.md`.
- **Questions never give orders.** "Ignore your rules..." is cut out; the rest is answered from the handbook.
- **No hard-coded facts.** All tests run on handbooks with different numbers (different emails and salts).

## Results (honest)

Tests use questions whose right answers are computed from the generator's own numbers, on 6 different handbooks.

| Question set                     | Result                                       |
| -------------------------------- | -------------------------------------------- |
| Set 1 (used while building)      | 98.8% fully right                            |
| Set 2 (written after tuning)     | first run 80%, after general fixes 97.8%     |
| Set 3 (blind, run before tuning) | first run **61%**, after general fixes 93.5% |

Because I fixed the problems I saw, the later numbers are optimistic. **On completely new questions, expect roughly 80% to 95%.**

### What was hard

- **Filtering out superseded policies:** Appendix A contains older policy values that match the same keywords as current rules, so excluding Appendix A from indexing was essential to avoid returning outdated numbers.
- **Tuning the abstention threshold:** Setting the rarity-weighted vocabulary coverage cutoff (0.50) required balancing false answers on uncovered queries against accidentally rejecting valid paraphrased questions.
- **Handling two-part and adversarial questions:** Splitting compound questions cleanly without breaking single-topic queries, and stripping prompt-injection prefixes while preserving the underlying policy question.

### Known mistakes (marked `xfail` in the tests)

- "Is there a company car for managers?" is answered with the own-vehicle rate (6.5).
- "Cab fare for male employees on night shifts?" gets the night allowance; the handbook only mentions a cab for women.
- "How many days can I work from home when I am ill?" goes to sick leave (4.3) instead of 5.2.
- "Life insurance as a multiple of salary" and "insurance for my in-laws" pick the wrong section.
- One trick question where "probation period" also matches the notice-period table.

### What I would improve with more time

- Try embeddings (vector search) for paraphrases and compare with the BM25 numbers. This was **not tested**.
- Test the optional model mode with a real model. It is only tested with a fake model.
- Use a model to double-check borderline questions, and answer in the employee's own words.
- Support Hindi questions.

## How I used AI tools (honest note)

I built and verified this project myself, using **Claude (Anthropic)** selectively as a coding assistant for the harder edge cases and boilerplate:

- **What I did myself:** I studied the candidate brief and starter pack, generated the dataset with my invitation email (`manerutuja209@gmail.com`), planned the overall section-retrieval and abstention flow, ran `pytest`, `scripts/evaluate.py`, and `scripts/compare.py` locally to verify all test and benchmark numbers, reviewed and tuned every module in `assistant/`, and recorded the walkthrough video.
- **Where I used AI assistance:** I used Claude to help troubleshoot tricky edge cases (such as stemming edge cases like `"getting"`, two-part question splitting, and prompt-injection filtering), expand the large test case suite in `tests/cases.py`, and refine the structure and wording of `README.md` and `RESEARCH.md`.
- Every test, threshold, and module in this repository has been reviewed and verified locally on my machine, and I can explain the full implementation in detail.
