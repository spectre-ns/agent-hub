# Accounting: an accounting office's work, as a module

The accounting module (`modules/accounting`) holds what Nova does for a chartered accounting office: personal tax (T1),
monthly bookkeeping with the client's books kept in Nova, corporate year-ends (T2), GST/HST returns, payroll, and
assurance engagements (a compilation under CSRS 4200, a review under CSRE 2400, an audit under CAS). The core knows
nothing of tax. The module names no firm: a firm's name, its people, agents, portal and demo are its practice's own
(the `overlays/tidewater` overlay is Tidewater Chartered Professional Accountants, a fictional office).

It builds on two modules (`requires = ["crm", "correspondence"]`): a client is the crm module's `Client`, and a message
to or from a client is the correspondence module's `Communication`, which belongs to the client's file.

## How work is split

Agents categorise, reconcile, read slips, chase what is missing, and draft returns, client messages and the words of
reports. People review a return and anything over the risk line, and sign what is filed. An agent never signs and never
files, and Nova has no EFILE connector and sends nothing to the CRA: a partner files from the firm's certified tax
software and records it on the return's own page, a signed move that asks for the CRA's confirmation number and the date
filed. Every figure (a return's lines, the books, materiality, a sample) is worked out in code, never by a model.

## What it holds

| What | Is |
|---|---|
| Clients | `Individual` (a person: date of birth, marital status, self-employment, SIN) and `Business` (business type, business number, fiscal year end), each a kind of the crm module's `Client`; `Relationship` (who owns a company, who is married to whom). The services a client has (`services`) is added to `Client`. The client number is the Client's `identifier`; the partner who answers for them is its `responsible`. |
| Engagements and billing | `Engagement` (one service, one year; a partner accepts it, signed, before its letter goes), `Invoice` (numbered by the hub, with the HST rate it charged) |
| Personal tax | `ReceivedDocument` (sorted into the slips in it), `TaxSlip`, `Receipt`, `Statement`, `T1Return` (worked out line by line, reviewed, authorised by the client on the portal, filed, assessed) |
| Books | `Account`, `JournalEntry`, `PeriodClose`, `BankReconciliation`, `BooksImport`, `BooksExport`, `TrialBalance`, `FixedAsset`, `FinancialStatements`, `ManagementReport`, `Budget`, `SalesTaxReturn`, `T2Figures`, `StandardChart` |
| Assurance | `EngagementFile`, `WorkingPaper`, `ReviewNote`, `Independence`, `RepresentationLetter`, `AuditRisk`, `AuditProcedure`, `Misstatement`, `BalanceConfirmation`, `QualityReview` |
| Rates | `TaxRate`: income tax by year, CPP, CPP2, EI, and HST from the day it applies. The module carries federal and Nova Scotia's for 2024 and 2025 (`seed_rates`); a firm enters the next year's, or another province's. A year with no rates is not estimated: a person drafts it. |

Every id carries the module's name: 27 workflows (`accounting-t1-return`, `accounting-engagement`, `accounting-month-end`...),
6 views (`accounting-firm-wip`...), 15 skills (`accounting-t1-draft`...), the roles (`accounting-partner`,
`accounting-manager`, `accounting-senior`, `accounting-staff`, `accounting-bookkeeper`, `accounting-payroll-admin`,
`accounting-admin`, and the agents' `accounting-document-clerk`, `accounting-tax-preparer`,
`accounting-bookkeeping-assistant`, `accounting-assurance-assistant`, and `accounting-client-portal` for the portal's
service), the data classes (`accounting-tax`, `accounting-books`, `accounting-client-documents`, `accounting-engagement`,
`accounting-engagement-file`, `accounting-payroll`, `accounting-rates`; a client's profile is crm's `crm-clients`) and
the actions (`accounting.t1-compare`, `accounting.books-month-post`...).

## What the practice says: `[practice.accounting]`

| Setting | Is |
|---|---|
| `firm` | the firm's name as it signs letters and reports (else the practice's name) |
| `place` | where it is, under its name on a report or a letter (left out when empty) |
| `fees` | a table, fee by service (`t1`, `bookkeeping`, `t2`, `gst-hst`, `payroll`, `compilation`, `review`, `audit`), for an engagement that names none |
| `slips.t4_full_year` | true holds every T4 read from a photo to a full year of regular pay, for a firm whose clients' T4s all are; any other goes to a person |
| `assurance.quality_review` | the kinds of engagement given an engagement quality review (CSQM 2), by a partner who is not on the team, signed before the report is dated (default: every audit) |

The practice also gives the firm's filing dates in `[[calendar.deadlines]]` (T1 filing, self-employed filing, balance
owing), the client number series (below), the portal (`[portal]`, workflows `accounting-client-sign` and
`accounting-t1-questions`), and what a won enquiry opens (`[practice.crm]`).

## A client number

A client number names one client: it is on their letters and is how they sign in to the portal. The hub gives it, the
next in a series (`CL-0001`), when an Individual or a Business is made, one series for both. The module's own addition to the crm module's `Client` (`extends/types/Client.toml`, its `[also]`) says the series,
`unique` and that a Client is abstract (each is an Individual or a Business); the kinds share Client's key (`CLI`) and
series. A firm that wants another prefix says it in its overlay, without replacing the type: `[types.Client] number = "TW-{seq:04}"` (Tidewater's), and `[types.Invoice] number = "TW-{year}-{seq:04}"` for its invoices (the module's are `INV-2026-0001`); see [overlays.md](overlays.md#a-practices-words-for-a-modules-type-typestypeid).

## Tests

`tests/test_accounting_office.py` (on the Tidewater overlay: a T1 walked from the engagement to the notice of assessment), `test_t1_calc.py`,
`test_t1_books.py`, `test_receipts.py`, `test_pdf_statements.py`, `test_document_intake.py`, `test_ledger.py`,
`test_books_import.py`, `test_reports.py`, `test_assurance.py`, `test_audit_parts.py`, `test_audit_demo.py`.
