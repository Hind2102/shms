# Site Hazard Management System (SHMS)

Hind Alhmoudi

## Abstract

SHMS links a refinery hazard observation to equipment, temporary protection, an accountable owner and independent verification of the repair. Workers assess risk and confirm separate suggestions from photo and text models. Three PPE checks reached 0.959–0.965 precision against object-derived labels on 1,620 SH17 photographs. Hard-hat precision fell to 0.281 on 5,000 external images. The application retains manual classification and distinguishes possible repeats from confirmed occurrences.

## 1. Motivation and objectives

The proposal identified four gaps in the existing reporting process. Cases were handled separately, staff had limited visibility of local hazards, closure records omitted how repairs were verified, and familiarity could make hazards easier to overlook. A leaking connection illustrates the first gap: two people may report the same leak, while a new leak after repair warrants investigation. SHMS links observations to equipment, gives each plant a live view, and retains repair evidence for subsequent teams. Photo suggestions give reporters a second look at visible PPE. The targets were 80% reporter acceptance, a suggestion within 20 seconds and dashboard and heat-map updates within five minutes.

## 2. Architecture and implementation

FastAPI serves the application. SQLite stores each shared submission and its cases in one transaction. Photo intake retains original metadata and permits a documented photography exception. A local Ollama text model proposes quoted observations across nine unsafe-act and thirteen unsafe-condition categories. Operators can edit, split, combine or dismiss them. Each confirmed case gets its own assessment, action and closure. Secondary tags add search terms without creating cases. Fingerprints protect retries, and snapshots preserve the original suggestions and human decisions.

Figure 1. The shared workflow maintains the audit history and supplies the management views.

The reporter selects both consequence and likelihood, explains the assessment and sees the product and risk band on the ADOSH-SF v4.0 matrix. The original proposal estimated likelihood from report history. Human assessment now accounts for exposure and existing controls. Recurrence remains a separate observation.

A corrected hazard goes to independent verification with an after-photo or explicit alternative, control type and residual risk. The accountable Area Owner can check another person’s repair in their plant. A participant in the repair must hand verification to an eligible colleague. An unresolved hazard goes to the Area Owner with its temporary measure or the reason no immediate action was safe. Supervisors review temporary risk and expiry. The case retains assignments, evidence, rejections and earlier closures.

## 3. Testing, evaluation and results

Table 1. Proposal objectives, implementation and evidence. Timings apply to the submitted local build.

| Objective | Implemented | Test | Result | Limitation |
|---|---|---|---|---|
| Return a suggestion within 20 s | Local YOLOv9e PPE check | Time upload to first suggestion | Recorded in release timings | One photo, warm model |
| Show report within 5 min | Dashboard count and heat map | Confirm report, check count, case pin and changed pixels | Recorded in release timings | Loopback and automated confirmation |
| At least 80% accepted without change | Record the offered and chosen category | Simulation and assisted review | Field target unmeasured | Shared prefills cannot estimate reporter acceptance |
| Identify and score hazards | Three released PPE checks, manual categories and human C × L | SH17 plus external photos and matrix tests | SH17 precision 0.959–0.965 | External hard-hat precision 0.281 |
| Document closure and routing | Area Owner, controls, action evidence and separate verifier | Exercise closure, rejection, reopening and stale decisions | Case and prior evidence retained | Synthetic cases, physical repair untested |
| Connect cases and show area history | Candidate and confirmed repeats, investigation, area map | Distinguish duplicates and distinct occurrences | Confirmed repeats linked to case history | Matching needs a human decision |

In paired development images the released model localized missing gloves on 45/76 bare hands in tight crops and 60/76 with wider context. All 12 wider gloved targets were unassessed. An operator can record a missed observation manually.

Software verification covers multi-case retries, stale decisions, permissions, migrations and audit exports. Desktop and mobile browser checks use synthetic cases. Scripted workflow timing excludes human decision time.

In a separately authored, frozen set of 34 synthetic descriptions, the final text classifier matched all expected observations on 20. Category precision was 18/22 (0.818) and recall was 18/33 (0.545). None of three multi-observation examples matched fully, and one response failed validation. Operators can correct suggestions and add missed hazards. These machine-authored labels provide preliminary evidence only.

The real timing check uses an Apple M5 Pro with a 15-core CPU and 24 GB unified memory. After one warm-up call, it uploads the same labelled image three times. The table reports maxima. The dashboard and map clocks start immediately before the confirmation request. The dashboard count is checked first and the heat-map pixels are compared afterward. Cold start, human decision time and refinery-network latency remain unmeasured.

### Model evidence and limitations

SH17 (Ahmad and Rahimi, 2024, CC BY-NC-SA 4.0) contains PPE objects and body parts. Geometric rules derive the image-level reference labels. Table 2 reports frozen YOLOv9e results at the 0.35 operating threshold. The historical detector-only p95 was 0.15 seconds per image. The project also compared YOLOv8s and a local Ollama vision-language model.

Table 2. Image-level agreement with reference labels on SH17 and the external Hard Hat Workers dataset.

| Image-level check | Precision | Recall | Specificity |
|---|---:|---:|---:|
| Hard hat, SH17 | 0.964 | 0.968 | 0.887 |
| Eyes/face, SH17 | 0.959 | 0.957 | 0.934 |
| Gloves, SH17 | 0.965 | 0.957 | 0.885 |
| Hard hat, independent set | 0.281 | 0.977 | 0.445 |

External hard-hat precision missed the 0.80 project target. Eyes and gloves lack external validation. Threshold and release choices used held-out comparisons, and the specificity criterion followed initial results. The vision-language prompt changed after inspection of test photos. No file or near-duplicate overlap was detected across SH17 splits. However, 1,487 of 1,620 test images shared a photographer with training. Pretraining overlap is unknown. Direct 17-class object detection also fell short of the published SH17 mAP50: YOLOv9e scored 63.6 against 70.9 and YOLOv8s scored 54.9 against 63.7. The discrepancy remains unexplained.

A simulated reporter accepted 97.2% of suggestions. Actual field acceptance remains unmeasured. In a 100-photo author audit, agreement was 81% for hard hats, 61% for eyes/face and 86% for gloves. The experimental floor-liquid model missed all five water-positive external images. The challenge had no dry controls. The check remains off by default. A photograph cannot establish chemical identity, concentration or temperature.

Hind Alhmoudi, the project author, states that she (R1) and two safety supervisors at her company (R2 and R3) each personally assessed the photographs, made their own manual judgements and confirmed every final response. She explains that the electronic forms were prefilled to save time. All three reviewers confirmed 60 photographs and 180 final responses each: 540 human-confirmed responses in total. R1 filled 26 blanks and corrected 2/154 ChatGPT suggestions. R2 and R3 changed 5/180 and 2/180 of R1’s prefilled answers. All three agreed on 175/180 questions (hard hat 59/60, eyes 56/60, gloves 60/60). Five answers differed across four photos. None selected “uncertain”. “Not assessable” counts were 20, 17 and 18 for R1–R3. Shared prefills limit agreement estimates. Blinded independence and detector accuracy remain unestablished by this study. The separate blinded protocol has received no qualifying returns.

## 4. Deliverables, setup and use

Repository: https://github.com/Hind2102/shms

The repository and source ZIP contain the application, migrations, samples, tests and evaluation results. Home opens with current hazards by severity and the equipment map. Employees and owners also see cases in their own facilities. The walkthrough links 130 assets to six Area Owners. Selecting a demo identity prompts for the displayed password (123). In normal mode each user signs in with their own credentials. Everyone can report. The server restricts case actions to authorized people and checks the verifier’s independence.

With Python 3.11 or newer, install the project in a virtual environment with the dev and yolo extras plus matplotlib. Use `python scripts/download_models.py --all` for the documented weights. From the project root, run `python scripts/start_review.py` and visit http://127.0.0.1:8766/welcome. The loopback walkthrough selects real YOLOv9e when available and labels mock suggestions otherwise. For optional text suggestions, start Ollama with `qwen2.5vl:7b` installed. Manual entry works offline. Back up an existing database and uploads before `alembic upgrade head`.

A supervisor or area owner reviews candidate matches for the same equipment and hazard type. Area-only matches carry weaker evidence. A reviewer distinguishes another observation of the same event from a distinct recurrence. The academic trigger opens an investigation after three confirmed occurrences within 30 days or a confirmed return after independent verification. First-report High or Extreme risk still alerts the supervisor immediately. Investigation records distinguish findings, corrective actions and effectiveness review.

Management can plot reports received and closures verified over a chosen period, then inspect assessed risk and repeated locations. Reports received, cases outstanding at period end and verified closures have separate counts. High and Extreme reports notify management and safety staff in the app. An owner receives the case requiring action. The prototype writes test email to a local outbox. A deployment would need a configured mail service and delivery checks to reach staff off-site. Authorized managers and supervisors can export a filtered audit package with case history, evidence and file checksums.

## 5. Conclusion

SHMS demonstrates how a worker can check local exposure, an owner can trace a repair, and management can investigate repeated reports. Tests on synthetic records establish software behaviour and local response times. Refinery-wide benefit and regulatory compliance require field evidence. External model performance, shared prefills and unmeasured reporter acceptance limit operational claims. Physical phone scanning and surveyed positioning remain unverified.

Sources: H. M. Ahmad and A. Rahimi, SH17 (2024). Abu Dhabi Public Health Centre, Process of Risk Management, version 4.0 (2024). The repository records dataset terms, checksums and evaluation protocols.
