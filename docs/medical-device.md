# The medical device pack

`packs/medical-device` is the quality system of a small medical device maker, Fundy Medical Instruments (fictional:
the company, its people and its devices are made up). It is written to ISO 13485:2016 and 21 CFR 820, the Quality
Management System Regulation (QMSR), which takes in ISO 13485 by reference. It also covers the post-market rules the
company sells under: 21 CFR 803 (medical device reports) and 806 (corrections and removals) in the United States, and
Canada's Medical Devices Regulations (SOR/98-282). `packs/ironbound` is the same pack for a maker in New Jersey that
also runs the company wiki, with a wiki agent that answers a person who mentions it in a comment on a wiki page (it
holds Wiki reader alone: it reads no record of the quality system, and never edits, files or signs a page).

This page maps each requirement to what does it in the hub. **It is not regulatory advice.** A company that uses the
hub for its quality system still validates it for that use (ISO 13485 4.1.6), writes its own procedures, and answers
for its own records.

```sh
PRACTICEHUB_DATABASE_NAME=devices practicehub --state state-devices init --pack medical-device --demo
```

The demo's agent reads its two complaints and drafts the reports decided on with the hub's own model (the default,
`PRACTICEHUB_DEFAULT_MODEL` or else `ollama/qwen3.5:4b`), as `practicehub agents run` does: what the demo shows the
agent wrote is what the model wrote. An answer the guards refuse is asked once more, then left with a person; a model
that fails or is unsure leaves the work with a person too, and the demo goes on around it (a complaint whose triage is
left open waits for it before anyone decides its reportability). Only where the default is `standin` (the tests) are
its answers the pack's stand-ins. On `packs/ironbound`, the wiki's Line clearance page is left unfiled, so a document
author makes it a controlled document from its page (**Make a controlled document**).

## How the work is split

An agent reads each complaint as it comes in, and drafts each adverse event report a person decided to make. It says
what happened, whether anyone was hurt and how badly, whether the device failed, and whether the complaint *may* be
reportable. Its rules (`GUARDS` in `pack.py`) refuse a reading that turns a stated injury into none, or a death into
less; one that says a serious injury, a death, or a malfunction that hurt anyone may not be reportable; and any
answer that says a complaint *is* or *is not* reportable, in any words ("makes it reportable", "must be reported",
"does not need reporting"), quoting those words so the second answer can change them. A draft report never says it
was filed. Every complaint,
whatever the agent read, goes to a person for the reportability decision. A person holds every decision the regulations put on a person, each signed with its meaning (21 CFR 11):

| Decision | Who | Signed as |
|---|---|---|
| Whether a complaint is reportable, to each regulator | regulatory affairs | Reportability decided |
| A design phase's review | an engineer not on the project; quality from verification on | the review's outcome |
| A design input (a requirement) | the change board, never its author | I approve this requirement |
| A verification's result | a verification engineer who did not run it | I confirm this verification passed |
| The acceptance of a device's residual risk | management, not the risk file's owner or its writers | Residual risk accepted |
| A device released for sale | regulatory affairs | Released for sale |
| A supplier's approval, for a scope and until a date | stock quality, not the supplier's writer | its approval |
| A purchase order | the inventory manager, not its writer | its approval |
| A received lot's release, once its required tests pass | stock quality, not its receiver | I release this lot for use: its identity, quantity and condition were checked and every required test passed |
| A nonconformance's disposition | stock quality, not its reporter | I approve this disposition of the nonconforming stock |
| A lot's release | quality, not its builder | the release check |
| A lot's rejection while in production, when it failed an acceptance test and cannot be reworked | quality, not its builder or its record's writers | I reviewed this lot's production record: the lot is rejected |
| An adverse event report's draft, and its filing | regulatory affairs | Filed with the regulator |
| A field action, and whether it was effective | management; quality | the gates' outcomes |
| A complaint's close | quality, not its investigator | the close review |
| Reading a procedure in force | each reader, for themselves alone | I have read and understood this document |
| An internal audit's report | its lead auditor, never its auditee | I report the findings of this audit |
| A management review's outputs | top management | I approve the outputs of this management review |

The hub sends nothing to a regulator. A person files each report (eMDR, or Health Canada's form) and records the
date and the regulator's reference.

## The company's records

| Record | What it is | Made final |
|---|---|---|
| Device | the device: its classes (FDA, Health Canada), clearance and licence, intended use, part, and the documents of its master record | released, then discontinued |
| Design project | the design history file: plan, inputs, outputs, verification, validation, transfer, each phase reviewed | transferred |
| Risk file | the ISO 14971 file: hazards scored severity times probability, controls, residual risk, benefit-risk | approved |
| Production record | one lot or serial built: documents used, acceptance tests, UDI, deviations | released or rejected |
| Equipment, calibration | measuring equipment, each calibration, and what an out-of-tolerance one accepted | each calibration |
| Complaint | from receipt to close: triage, reportability, investigation, reports, close | closed |
| Adverse event report | one report to the FDA or Health Canada, due as its rule says | submitted or withdrawn |
| Field action | a correction or removal (recall) | closed |

The modules it builds on, installed with it (`[practice] requires`): **dms** (controlled documents and training), **qms** (CAPA,
internal audits and management reviews),
**inventory** (parts, lots and serials, builds and genealogy; approved suppliers, purchase orders, receiving
inspection and nonconformance, under its regulated policy) and **plm** (change orders, requirements and
verifications).

The demo signs the inventory policy at its regulated level: stock comes in only on a goods receipt against a placed
order from a supplier approved for the part, and waits in inspection until its required tests pass and someone
other than its receiver releases it. Its mouthpiece supplier is approved, a flow sensor maker waits for quality, one
lot of mouthpieces is released and one waits for its certificate, and the cut-lip complaint's mouthpiece lot is held
by a nonconformance found from that complaint.

The demo's controlled documents came over from the old quality system, each due for review a year after it came into
force, and each owned by a document author, so its revision and its periodic review go to its owner by name: June the
SL-100's design and production documents and the Mini's design inputs, Ines the quality procedures. Two have dates
that have already come, so document control's morning checks find work on the first day:
SOP-120 Receiving inspection is due for its periodic review (its owner, Ines, is asked), and Ken has not read QN-031,
a quality notice Production had 30 days to read (Ines is told it is overdue, and Ken is reminded).

## ISO 13485:2016 and 21 CFR 820

| Clause | Requirement | In the hub |
|---|---|---|
| 4.1.6 | Validation of software used in the quality system | The company's to do. The tests (`tests/test_medical_device.py`, `tests/test_rules.py`) state what the hub enforces, as a starting point |
| 4.2.3 | Medical device file | Device: its classes, intended use, and its master record's documents (`dmr`) |
| 4.2.4 | Control of documents | dms: review, approval, revisions, periodic review, obsolescence |
| 4.2.5; 820.35 | Control of records | The track: every write and signature in one hash chain (`practicehub verify`). Records in a final state are never changed; one is corrected by a record that reverses it |
| 5.6 | Management review | qms management review: the figures of its period counted for it (CAPAs and audits; the complaints received, by state, and the adverse event reports filed, by regulator, as the pack names them in `[[practice.qms.review_figures]]`), its inputs by the topics of 5.6.2 (a row laid out for each of the twelve as it is prepared, and not recorded as held until each says what it showed: `[practice.qms] review_inputs_required`), and its outputs (each decision with an owner and a due date), approved and signed by top management |
| 6.2 | Competence, training, and its records | dms training records: a document names who must read it (roles, or people). Each revision in force asks each of them, one record per person per revision, due in 30 days unless the document says, then overdue and its owner told; done only by the reader's own signature. Someone given the role later is asked the next morning; a revision replaced before it was read withdraws what was waiting. The Training view shows who has still to read what |
| 6.3, 7.6 | Monitoring and measuring equipment | Equipment and Calibration: equipment due within two weeks goes to production each morning, to be calibrated by its own due date; an out-of-tolerance result sends quality to assess what the equipment accepted since its last calibration; a received lot's test result names the equipment it was measured with, and is not recorded when that equipment is out of service or was due for calibration before the day it was tested |
| 7.1 | Risk management | Risk file: a hazard scored 10 or more has a control, every control is verified, no residual risk is 10 or more, and management accepts the residual risk |
| 7.3.2 to 7.3.8 | Design planning, inputs, outputs, review, verification, validation, transfer | Design project: each phase a task and a review, the reviewer kept off by `not_by` (the lead, the project's writers, the phase's author). Its transfer is not submitted for review until its risk file is approved, management having accepted the residual risk (`md.risk-file-approved`, `CHECKS` in `pack.py`; ISO 14971 clause 9); approved, it marks the device's design transferred |
| 7.3.2 e) (traceability) | Inputs traced to their need, their outputs and their verification | A requirement names its parent, its part, what satisfies it (parts, documents), and its latest verification and how that ended (planned, run, passed or failed), of its revision in use: a change that releases it at its next revision clears a verification that ended before, until it is verified again; the plm Requirements view's Trace shows each |
| 7.3.3 | Design inputs | plm requirements of the project, each derived from a user need, saying how it is verified, and approved by the change board, never by its author. The inputs are not submitted for review while one is a draft or in review |
| 7.3.6 | Design verification | plm verifications: each run by the person it is planned for and reviewed by a verification engineer who did not run it; passed, the requirements it covers are verified. The project's verification is not submitted until every requirement is verified or obsolete |
| 7.3.9 | Design changes | plm change orders |
| 7.3.10 | Design and development files | The design project, its reviews and its documents |
| 7.4.1 | Purchasing process: suppliers evaluated and approved | inventory suppliers: approved by stock quality (never the supplier's writer) for a scope and until a date, reviewed before it lapses; at the regulated level a part is bought only from a supplier approved for it |
| 7.4.2 | Purchasing information | A purchase order's lines and its requirements (what the supplier must meet and send), approved by the inventory manager, never its writer, before it is placed |
| 7.4.3, 8.2.6 | Verification of purchased product | A goods receipt against a placed order line, never over it; the lot waits in inspection until the part's required tests are recorded and pass (a measured value against its limits, the equipment it was measured with, the evidence attached), and stock quality, never its receiver, releases or rejects it |
| 7.5.1 | Production control | Production record (the device history record before the QMSR; type `DeviceHistoryRecord`, key DHR), completed by its builder |
| 7.5.8; 820.45 | Identification; labeling | The UDI on each lot or serial; the label is one of the lot's documents |
| 7.5.9 | Traceability | inventory: lots, serials and the genealogy of each build |
| 8.2.1, 8.2.2; 820.35(a) | Feedback; complaint handling and its records | Complaint: device, date received, lot, serial, UDI, the reporter and their contact, what happened, the investigation (who and when are stamped), the corrective action, the reply to the complainant, and whether it was reportable and why |
| 8.2.3 | Reporting to regulatory authorities | Adverse event reports (below) |
| 8.2.4 | Internal audit | qms internal audit: its scope and the documents it audits against, its findings graded; the lead auditor, never the auditee, signs its report; closing it opens a CAPA for each major or minor nonconformity, raised from the audit, and can plan the next one |
| 8.3, 8.3.2 | Control of nonconforming product; its disposition | inventory nonconformance: opening one holds its lots at once; the disposition (use as is under a written concession, rework, return under the supplier's RMA, scrap) is signed by stock quality, never its reporter; held stock leaves quarantine only by it. One found from a complaint names it (`source`), so the complaint's Linked tab shows it. A receipt rejected at inspection opens one |
| 8.3.3 | Nonconforming product found after delivery | Field action |
| 8.2.6 | Release of product | A lot with a failed acceptance test is not submitted for release: it is reworked and retested, or quality rejects it while it is in production, signed, which ends its builder's work; quality releases it, never its builder or an agent; a released record is final |
| 8.5.2 | Corrective action | qms CAPA, opened from a complaint's close or an audit's finding, naming the record it was raised from and the documents it affects: its agreed plan opens each for revision, and it is verified once each is approved again |

## Post-market reporting

| Rule | In the hub |
|---|---|
| 21 CFR 803.50: 30-day report (death, serious injury, a malfunction that would be likely to cause one) | Decided on the complaint; due 30 days from the day it was received |
| 21 CFR 803.53: 5-day report (remedial action to prevent an unreasonable risk; the FDA asked) | Due 5 *calendar* days from receipt: the rule's are work days, so this is never later |
| Medical Devices Regulations s. 59 to 61: mandatory problem reports, 10 days (death, serious deterioration in health) or 30 days (could cause one if it recurred) | Decided on the complaint; due 10 or 30 days from receipt |
| A report's deadline | Its review is due two days before the report's due date and its filing by it, so the work says the date the report does; a report filed after its due date says why (`late_because`); a filing date is never in the future |
| 21 CFR 806.10: report of a correction or removal, within 10 working days of starting it | Field action: one done to reduce a risk to health is not marked notified (and checked for effectiveness) without the FDA's reference |
| Medical Devices Regulations s. 63 to 65.1: recalls, reported on or before the day the recall starts | Field action: the same, with Health Canada's reference |

## Gaps

What the pack does not do yet:

- **Distribution records** (Medical Devices Regulations s. 52 to 56; the consignees of a recall). A field action lists
  its consignees by hand; nothing yet records which lot went to whom.
- **Supplemental reports** (21 CFR 803.56). A report once filed is final; new information is a new report, opened
  by hand.
- **Builds from stock.** A production record names the documents and tests of a lot, but does not yet consume
  its components' stock or name the inventory build that made it, so the genealogy from a device lot to its
  mouthpiece lot is told in the nonconformance's words, not linked.
- **Process validation** (ISO 13485 7.5.6) and **servicing** (7.5.4): no records of their own.
- **Retention periods** (4.2.5): the hub keeps everything; it does not yet say how long a record must be kept.
- **A management review's complaint figures** count the complaints received in its period, by the state each is in
  now, and the adverse event reports filed in it, by regulator (`[[practice.qms.review_figures]]` in the pack). A
  report still open at the period's end, or one filed late, is not yet counted apart.
