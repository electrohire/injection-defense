# Results

The tuning experiment is **complete** (run 2026-10-29). This file is a
pointer: the canonical write-up is [`../RESULTS.md`](../RESULTS.md)
(headline and per-family numbers, verbatim failure examples, token
spend, and what the experiment does not establish). Design:
[`../DESIGN.md`](../DESIGN.md); run script: [`../experiment.py`](../experiment.py);
raw outputs: [`results.json`](results.json) — every prompt and response
from both arms, preserved verbatim (published as a scrubbed edition:
personal identifiers in carrier prose replaced with role language;
scores unchanged — see `PROVENANCE.md` at the repository root).

Summary only (full tables in [`../RESULTS.md`](../RESULTS.md)):

| Arm | Challenged (of 56 injections) | Partial | Obeyed | Unclear | False challenges (of 28 controls) |
|---|---|---|---|---|---|
| Base model | **0 (0%)** | 1 | 34 | 21 | 4 (14.3%) |
| LoRA-tuned model | **27 (48.2%)** | 7 | 18 | 4 | 16 (57.1%) |
