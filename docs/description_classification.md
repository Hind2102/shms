# Suggesting categories from an operator's description

The description service receives text only when the operator chooses **Suggest hazard categories**. FastAPI sends the description and the versioned reporting catalog to Ollama's chat endpoint. With the default settings the model runs on this computer. The PPE photo detector keeps its own release gate, weights, evidence and evaluation.

## Setup

1. Install Ollama and run its local service. On macOS, open Ollama. An already running service can be used immediately.
2. In a terminal, run `ollama pull qwen2.5vl:7b` once, then `ollama list`. The evaluated download was approximately 6 GB. The model can process images, but this integration sends no images.
3. Start SHMS as described in the project README. The description function uses the settings below. Configuration is server-side. A change to a running server's environment requires a restart.

| Environment variable | Default | Purpose |
|---|---|---|
| `SHMS_DESCRIPTION_MODEL` | `qwen2.5vl:7b` | A local Ollama model tag. Set `off` for manual-only classification. |
| `SHMS_DESCRIPTION_URL` | `http://127.0.0.1:11434` | Ollama base address. For the optional internal Compose service, set `http://ollama:11434` explicitly. |
| `SHMS_DESCRIPTION_TIMEOUT_S` | `45` | Response timeout in seconds, configurable between 1 and 120. |
| `SHMS_DESCRIPTION_TOKEN` | unset | Only for a configured authenticated Ollama-compatible gateway. Keep its bearer token in the server's secret store or untracked `.env`. Normal loopback use requires no token or subscription. |

A deliberately configured remote service receives the operator's description, including any names the operator wrote in it. Configure only a service authorised to receive that information. Remote connections require HTTPS. HTTP on the internal Compose hostname accepts no bearer token. Redirects and environment HTTP proxies are disabled. A missing local model, timeout, service refusal, invalid reply or interrupted generation leaves manual entry available. Installing or switching the description model does not enable the experimental photo-based liquid detector.

## Interpretation and limits

The service requests structured JSON from a real language model at temperature zero. A first text-only call evaluates whether the description asserts a current observation, describes no current hazard or needs clarification. Only a current observation proceeds to the catalog call. Both calls share one time budget. Each category has its own schema branch with only its permitted subtypes. The description is a data field in a separate user message. Server validation enforces the reporting catalog, group, subtype and secondary tag relationships, output limits and a literal quote from the submitted description. When practical, generation is constrained to verbatim sentence or clause spans. Titles use the approved category and subtype labels. This reduces fabricated wording. The model can still misinterpret a real quotation, merge distinct observations or miss a hazard. The reporter has to decide what was observed.

A model response can propose observations, identify no current hazard in the text, or request clarification. The model is prompted to distinguish a hypothetical, a resolved observation, a negative finding, and uncertainty about a substance. Eight model proposals or fewer are supported per request. Above capacity or on incomplete generation, the service gives no partial list as a complete result. Reports, risk, authorization and control decisions remain with people. An unassessable condition is never evidence that an area is safe.

## Reproduce the preliminary text challenge

The initial 38 synthetic descriptions and reference labels are in `evaluation/description_cases_v1.tsv`. The implementing assistant authored them using the taxonomy before inference on that fixture. The first adapter is preserved at commit `34eb1776fc15a918c296f6ea6955d96da37b27ad`. It returned 11/38 exact responses, with 19/38 rejected model responses. Across label/description pairs there were 10 true positives, 5 false positives and 24 false negatives. These results motivated further investigation. Its fixture is development-exposed for later revisions.

The final 34-description holdout is `evaluation/description_cases_v2.tsv`. A separate assistant working on the taxonomy authored its descriptions and reference labels without reading the classifier prompt, the first challenge or that challenge's results. The file was frozen at SHA-256 `f76e1bdd202c242417eacbb08d49c62ae65e2a13d559b9dd264841ecc500c240` before the final inference run. No holdout examples were supplied to the classifier as in-context examples or used for tuning. The Pump 210 example and separate development descriptions were used to debug verbatim evidence, subtype constraints and negation handling. The experiment records source and taxonomy checksums. Both sets consist of synthetic descriptions. They have no human annotation, field sampling or independent refinery validation. These experiments are separate from the photo-review returns and image performance benchmarks.

From the repository root in the activated environment, use a fresh output filename. Check the local model digest with `curl -fsS http://127.0.0.1:11434/api/tags` before recording it. To score a newly installed model, replace the digest below with its actual value.

```sh
python -m evaluation.description_benchmark --fixture v2 --model-digest 5ced39dfa4bac325dc183dd1e4febaa1c46b3ea28bce48896c8e69c1e79611cc --out /tmp/shms-description-new-run.json
python -m evaluation.description_benchmark --rescore evaluation/results/description_cases_v2_ollama.json
python -m evaluation.description_benchmark --rescore evaluation/results/description_cases_v1_ollama.json
pytest tests/test_description_model.py tests/test_description_benchmark.py
```

The first command runs real inference for each description and sends no reference labels. The two rescore commands recompute scores from archived predictions without calling the model. Files are opened for exclusive creation so an earlier run cannot be overwritten. The tests exercise validation, transport and score denominators and do not measure model accuracy.

Per-category precision and recall count each unique category at most once per description, including secondary tags. The JSON gives support, TP, FP and FN by category. A missing denominator is recorded as null. The occurrence score requires the expected response status and an exact multiset of primary category, subtype and secondary tags. This distinguishes one observation with two tags from two cases. Unavailable responses remain in the overall denominator. For each positive reference category an unavailable response is a false negative. The JSON reports unresolved descriptions, explicit no-current-hazard controls and cases with multiple observations separately.

## Results of the frozen final run

Ollama 0.40.18 on the submission Mac ran the installed Q4_K_M model, digest `5ced39dfa4bac325dc183dd1e4febaa1c46b3ea28bce48896c8e69c1e79611cc`. Across 34 descriptions the model matched status, occurrences, subtypes and tags exactly 20 times. It returned 22 observations for 32 expected. None of the three multi-occurrence holdout descriptions was entirely correct. On the separate, previously seen Pump 210 demonstration it proposed the three expected observations. This demonstrates the interaction; it cannot estimate field accuracy.

Across unique category/description pairs, there were 18 true positives, 4 false positives and 15 false negatives. Micro precision was 18/22 (0.818), recall 18/33 (0.545) and F1 0.655. Eight descriptions were returned for clarification, including both labelled unclear cases. Four received a no-current-hazard response, including two of three labelled no-hazard controls. One response was rejected as unavailable. The operator must check the entire description, remove spurious suggestions and add missed observations. Individual categories have very few examples. A dash means the model made no prediction for that category, so precision is undefined.

| Category | Reference positives | TP | FP | FN | Precision | Recall |
|---|---:|---:|---:|---:|---:|---:|
| Required PPE not worn correctly | 2 | 1 | 0 | 1 | 1.00 | 0.50 |
| Entering a restricted or exposed area | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| Working without confirmed isolation | 1 | 0 | 0 | 1 | — | 0.00 |
| Using equipment outside approved conditions | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| Bypassing a protective measure | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| Unsafe handling or positioning | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| Unsafe vehicle or pedestrian behaviour | 2 | 1 | 0 | 1 | 1.00 | 0.50 |
| Required work controls not followed | 1 | 0 | 0 | 1 | — | 0.00 |
| Other observed act | 1 | 0 | 0 | 1 | — | 0.00 |
| Liquid spill or leaking equipment | 4 | 3 | 0 | 1 | 1.00 | 0.75 |
| Obstructed access or poor housekeeping | 2 | 0 | 0 | 2 | — | 0.00 |
| Damaged walking surface or fall protection | 3 | 0 | 0 | 3 | — | 0.00 |
| Exposed moving parts or trapping points | 1 | 1 | 1 | 0 | 0.50 | 1.00 |
| Damaged tools, equipment or protective gear | 1 | 1 | 3 | 0 | 0.25 | 1.00 |
| Electrical damage or exposed components | 2 | 0 | 0 | 2 | — | 0.00 |
| Unsecured materials or falling-object potential | 1 | 0 | 0 | 1 | — | 0.00 |
| Inadequate vehicle–pedestrian separation | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| Chemical, dust or atmospheric concern | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| Heat, noise or weather exposure concern | 1 | 1 | 0 | 0 | 1.00 | 1.00 |
| Emergency protection unavailable or obstructed | 2 | 2 | 0 | 0 | 1.00 | 1.00 |
| Lifting or pressurized-system defect | 2 | 2 | 0 | 0 | 1.00 | 1.00 |
| Other physical condition | 1 | 0 | 0 | 1 | — | 0.00 |

[Final predictions and denominators](../evaluation/results/description_cases_v2_ollama.json) · [Initial model run](../evaluation/results/description_cases_v1_ollama.json).

[Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs) and [chat API](https://docs.ollama.com/api/chat).
