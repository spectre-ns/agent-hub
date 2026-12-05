# The clinic module

`modules/clinic` is what a family medicine practice runs: its patients, visits, results, prescriptions, referrals,
messages and claims, the workflows that walk them, and the agents that prepare the administrative work. A clinician
decides and signs; no agent signs a clinical decision. It knows no one clinic: `overlays/harbourview` (Harbourview
Family Medicine, fictional) is an overlay on the base organization that names one, with its hours, portal, people, agents and demo.

It requires `correspondence` (the shared `Communication` and the data class `correspondence`) and needs only the core.

## What it brings

- **Types**: FHIR R4 resources, so they can move to Medplum unchanged: `Patient` (a core `Subject`), `RelatedPerson`,
  `Coverage`, `Encounter` (a visit, a `Booking` from booked to finished), `Composition` (the visit note),
  `Observation` (a lab result), `Condition`, `AllergyIntolerance`, `Immunization`, `MedicationRequest`,
  `MedicationStatement`, `ServiceRequest` (a referral or a lab order), `DiagnosticReport`, `Task` (a follow-up),
  `ChargeItem`, `Claim`, `QuestionnaireResponse` (the intake form), `Consent` (a privacy directive). Every record but
  the patient is owned by its patient (or visit) and listed on the chart.
- **Messages**: a patient's message is the correspondence module's `Communication`. The clinic adds a `status`, the
  `handling` of a message from received to closed (its lifecycle) and the `clinic-patient-question` workflow through
  `extends/types/Communication.toml`, whose `[also]` table adds the type-level keys the shared type leaves unset
  ([overlays.md](overlays.md#modules-an-overlay-requires)). A clinic message is therefore not a FHIR resource: it keeps
  the shared shape (`direction`, `channel`, `subject` line, `body`, `at`), and its owner is the patient.
- **Workflows**: `clinic-appointment-request` (a visit from request to the end of the visit and its note),
  `clinic-new-patient-intake`, `clinic-lab-result-review`, `clinic-patient-follow-up`, `clinic-patient-question`,
  `clinic-prescription-renewal`, `clinic-referral`, `clinic-privacy-request`, `clinic-visit-claim`.
- **Skills** (agents): `clinic-intake-review`, `clinic-slot-proposal`, `clinic-visit-note-draft`, `clinic-visit-coding`,
  `clinic-claim-submit`, `clinic-renewal-prep`, `clinic-lab-triage`, `clinic-referral-letter`; **blocks**
  `clinic-patient-message-screen` (the red-flag screen), `clinic-patient-reply-draft`, `clinic-lab-range-check`,
  `clinic-missed-appointment-fee`, `clinic-post-claim-to-erp`.
- **Roles**: `clinic-physician`, `-nurse`, `-front-desk`, `-scheduler`, `-intake-coordinator`,
  `-documentation-assistant`, `-clinical-assistant`, `-billing`, `-practice-manager`, `-medical-director`,
  `-patient-portal`, `-lab-interface`. **Data classes**: `clinic-demographics`, `-intake`, `-visits`, `-clinical`,
  `-billing`, `-privacy` (and `correspondence`, the shared one). Which roles own the practice's policy
  (`policy_owner`, `member_admin`) is the practice's say, in its overlay's `pack.toml`.
- **Code** (`pack.py`): the actions `clinic.clock-now`, `clinic.lab-flag`, `clinic.notice-send`, `clinic.patient-details`,
  `clinic.visit-not-held`, `clinic.visits-missed`, the guards on skills' answers, the stand-ins that let the practice
  run with no model, and the one-line summaries of its records.

## What a practice brings

Its `[practice]` settings (name, time zone, privacy law, outbox rules), `[[subjects]]` (the patient), `[calendar]`
(hours, slot length), the booking `[portal]`, its members and agents, and its demo. Another clinic is another overlay on
the base organization (see `overlays/harbourview`) that `requires = ["clinic>=1", "correspondence>=1"]`.
