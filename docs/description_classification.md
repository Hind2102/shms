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

The service requests structured JSON from a real language model at temperature zero. The description is a data field in a separate user message. Server validation enforces the reporting catalog, group, subtype and secondary tag relationships, output limits and a literal quote from the submitted description. When practical, generation is constrained to verbatim sentence or clause spans. Titles use the approved category and subtype labels. This reduces fabricated wording. The model can still misinterpret a real quotation, merge distinct observations or miss a hazard. The reporter has to decide what was observed.

A model response can propose observations, identify no current hazard in the text, or request clarification. The model is prompted to distinguish a hypothetical, a resolved observation, a negative finding, and uncertainty about a substance. Eight model proposals or fewer are supported per request. Above capacity or on incomplete generation, the service gives no partial list as a complete result. Reports, risk, authorization and control decisions remain with people. An unassessable condition is never evidence that an area is safe.

## Reproduce the preliminary text challenge

`evaluation/description_cases_v1.tsv` contains 38 synthetic descriptions and the expected status and observation labels. The implementing assistant authored both the examples and the reference labels from the agreed taxonomy before executing the classifier on the fixture. They are separate from the prompt, from human review returns and from the SH17 image benchmarks. They have no independent human validation. The development example about Pump 210 was used to refine prompt instructions and enforce exact quotations before the scoring run. It is excluded from the 38 examples. The evaluation file is checked against SHA-256 `28ed325c61590ac26a99857487af06f249a0b762f456cb3604c3b62698edbe56`. The adapter records its implementation and catalog checksums in the output.

From the repository root in the activated environment, use a fresh output filename. Check the local model digest with `curl -fsS http://127.0.0.1:11434/api/tags` before recording it. To score a newly installed model, replace the digest below with its actual value.

```sh
python -m evaluation.description_benchmark --model-digest 5ced39dfa4bac325dc183dd1e4febaa1c46b3ea28bce48896c8e69c1e79611cc --out /tmp/shms-description-new-run.json
python -m evaluation.description_benchmark --rescore evaluation/results/description_cases_v1_ollama.json
pytest tests/test_description_model.py tests/test_description_benchmark.py
```

The first command runs real inference for each description and sends no reference labels. The second rescores previously generated predictions without calling the model. Files are opened for exclusive creation so an earlier run cannot be overwritten. The tests exercise validation, transport and score denominators and do not measure model accuracy.

Per-category precision and recall count each unique category at most once per description, including secondary tags. The JSON gives support, TP, FP and FN by category. A missing denominator is recorded as null. The occurrence score requires the expected response status and an exact multiset of primary category, subtype and secondary tags. This distinguishes one observation with two tags from two cases. Unavailable responses remain in the overall denominator. For each positive reference category an unavailable response is a false negative. The JSON reports unresolved descriptions, explicit no-current-hazard controls and cases with multiple observations separately.

[Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs) and [chat API](https://docs.ollama.com/api/chat).
