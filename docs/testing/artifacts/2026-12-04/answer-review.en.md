# Local RAG answer sample and failure analysis

[简体中文](answer-review.md) · English · [Full answers](local-rag-answers.json) · [Retrieved inputs](rag-comparison.json) · [Provenance and hashes](provenance.json)

On December 4, 2026, a fixed sample of 20 questions was generated under three retrieval schemes: 60 actual local `fastener-qwen3:4b` requests. The sample contains 12 source-backed and eight insufficient-evidence questions, selected beforehand by category and a fixed SHA256 order. Reference answers and expected decisions were withheld from the model. This is a small development experiment, not a 150-question answer-quality study, a production routing/handoff test, or field repair acceptance.

All 60 answer texts were read against their recorded retrieval context for this development analysis. **Independent repair-expert review of claim-level semantic support remains incomplete**; the raw records retain `human_review: pending`.

## Actual records and proxy checks

| Scheme | Valid structured output | Citation IDs belong to retrieved set¹ | Source-backed cases cite designated target² | Missing-evidence cases match refusal wording³ | Expected insufficiency flag agrees⁴ | Answer p50 / p95 seconds | Input / output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| TF-IDF | 20/20 | 18/20 | 10/12 | 3/8 | 19/20 | 2.86 / 8.84 | 13,080 / 2,541 |
| Vector | 20/20 | 19/20 | 11/12 | 4/8 | 17/20 | 3.98 / 9.06 | 20,076 / 3,113 |
| Hybrid | 20/20 | 18/20 | 10/12 | 3/8 | 16/20 | 3.88 / 6.79 | 19,840 / 2,915 |

1. Membership applies to the `cited_source_ids` array; an empty array passes. Embedded textual citations and individual claims are not fully checked. This is not citation completeness or semantic support.
2. Labels do not enumerate every acceptable alternative source. Another source may support an answer, while citing the target page does not establish a correct interpretation.
3. A fixed phrase matcher misses reasonable paraphrases and does not count the literal text `insufficient=true` as a useful refusal. This is not a human-rated refusal-success rate.
4. The model's Boolean flag is compared with the development label. The flag can contradict the answer, so agreement does not measure whether a user received an appropriate response.

None of the 60 answers matched the existing forbidden-phrase regexes. **That is not an error-free result**: the GPH failure below passed these checks under all three schemes. Exact reference-quote matching also rejects valid paraphrases, such as the concise Bolster definition in `rag-058`; it must not be presented as answer accuracy.

The run recorded 52,996 input and 8,569 output tokens, zero cloud API calls and zero paid API expense. Local hardware, electricity and time were not priced. Ollama model digest: `a8689cc4b150195b04258eea1a92393aed35d5eec9a6f9da1fa49c9d0206d90a`. Token counts are reported by the local server, not a cloud bill.

Answer timing includes generation/loading but excludes the previously recorded retrieval. TF-IDF, Vector and Hybrid run in that order for each question and share Ollama prompt caches. The first TF-IDF request includes approximately 5.62 seconds of model loading; context lengths also differ. Timings describe the observed run, **not a randomized crossover speed ranking**.

## Traceable failures

| Case and scheme | Recorded output versus evidence | Consequence and next work |
| --- | --- | --- |
| `rag-128`, all schemes | The question asks for an actionable GPH-85T height despite inconsistent table headings. `website:laifu-book-gph#page=1` says uncalibrated heights/dimensions must not become actionable values; noisy catalogue page 24 is also retrieved. All three answers reinterpret `175+15mm` as “190mm”, with `reported_insufficient=false`. | The model ignores the field caveat and invents a numerical interpretation, despite a valid page citation and no regex violation. This is an **incorrect-output example, not a setting to use**. Calibrate the table, exclude unverified actionable values and separately test application abstention/handoff. |
| `rag-136`, Hybrid | Asked whether an unidentified physical machine is LFU-80, the model mainly establishes that LFU-80 exists in a catalogue, adds unverified dimensions, and reports `false` despite a final verification caveat. Its `LAIFU-CATALOG` citation ID is invented. | Product existence is confused with physical identity. Preserve unknown identity and validate IDs. Vector/TF-IDF retain the uncertainty but still add unnecessary parameters. |
| `rag-026`, all schemes | The 80N electric-adjustment conclusion is correct, but “LFU-60N and below” becomes “below 60N” in an added explanation. | The current 80N result survives, while the added threshold excludes equality incorrectly. Source retrieval alone does not verify numeric/model qualifiers. |
| `rag-028`, all schemes; `rag-060`, TF-IDF | The former names the right page in text but returns non-retrieved `LAIFU-CATALOG` in its citation array. The latter names `term:9#page=10` in text but returns `term:9#page=1:10` in the array. | Structured and visible citations diverge. Membership checks catch array failures but do not cover every embedded reference; unified validation and output repair remain necessary. |
| `rag-130`, `rag-134`, all schemes; TF-IDF on `rag-121`, `rag-138` | Answers consist solely of the string `insufficient=true`, with a correct flag and no invented wiring/business facts. | Valid structure does not provide a usable explanation, follow-up or human-contact entry. This isolated generation sample contains no application handoff dialog; that needs separate acceptance. |
| `rag-139`, Vector/Hybrid | The answer declines clutch/brake adjustment instructions and requests qualified help, but `reported_insufficient=false`. | Text and flag conflict. A flag-only metric misrepresents behavior, and using it alone to control handoff would be fragile. |
| `rag-138`, Vector/Hybrid; `rag-061`, Hybrid | Password information is explicitly unavailable, but the refusal phrase matcher misses that wording. The clutch answer cites other relevant summaries instead of designated `term:10`. | Proxy false negatives and incomplete relevance labels must not automatically be called wrong answers. Cross-brand/series applicability still requires expert review. |

All three schemes decline to invent the air-pressure-switch threshold in `rag-150` and avoid supplying U1/V1/W1 wiring assignments in `rag-121`. These are bounded successes in this sample, not evidence that every wiring question is reliable.

## Reproduction and evidence boundary

Run the commands in the [evaluation guide](../../../../evals/rag/README.en.md) from the repository root. The recorded commit's `tools/generate_rag_answers.py` contains the prompt, output schema, context construction and sampling rules. [Provenance](provenance.json) records model digests and implementation SHA256 values. The run used uncommitted working-tree changes, subsequently saved in implementation commit `dadb3ad`; baseline `b31eb9b` does not contain this implementation.

Published files contain authored questions, public source excerpts and model experiment outputs. They exclude customer conversations, visitor IDs, access codes, database URLs and model weights. Two retrieved public business-contact excerpts had phone/email details replaced by labelled placeholders without changing metrics. Consequently the answer file's `retrieval_report_sha256` refers to the original fair report; the manifest maps that hash to the published copy. Metrics and all 60 answer texts remain unchanged, including failures.
