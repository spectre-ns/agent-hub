# Document control (`dms`)

Controlled documents (policies, procedures, forms) that are reviewed, released and read. The module needs only the core.

## A document is a page

`Document` extends the core's `Page`: it has a `title`, a `body`, a `parent` and a `keeper`, so it sits in the one page
tree with the wiki's pages and every other kind of page, and `[[Title]]` (or `[[SOP-014]]`, its number) links it. Its key
is `DOC`, its data class `documents`. The keeper is the person who writes its revisions (before module version 11 this
was the document's own `owner` field; the module's upgrade carries each document across).

## Its content is an office file

The document's `file` field says `office = true` (docs/overlays.md, "A file edited in the office suite"): an OpenDocument
file (`.odt`, `.ods`, `.odp`) is edited together in Collabora Online while the document is a draft, and each save is a
new version of the document. Once it is sent for review the file opens read-only. A PDF is kept as it was filed (the
wiki-sop module files a PDF of a wiki page).

## Its workflow: `dms-document`

States: **draft**, **review**, **released**, **superseded**, and **retiring** (a proposal to supersede a released
document or a draft, decided by a document controller who signs; kept, it goes back where it was).

- draft: the keeper writes the revision and sends it for review (a task, due in 14 days, escalated to a document controller).
- review: a document controller who did not write it signs the release, or returns it with the reason (written on the
  document as *Returned because*).
- released: in force until it is revised (back to draft, the next revision) or superseded. The release sets *Effective
  from*, *Review by* (a year on) and asks each person the document names to read it (`dms-training`).
- superseded: no longer in force; nothing walks it.

`dms-periodic-review` is a separate workflow started by the clock: a released document past its *Review by* date goes to
its keeper to confirm it is still right, or to ask for a revision, which `dms-document` opens.

## Version 11 (from 10)

| Before | Now |
| --- | --- |
| workflow `dms-review` | `dms-document` (replaces it) |
| status `in-review` / `approved` / `obsolete` | `review` / `released` / `superseded` |
| field `owner` (member) | `keeper` (the page's) |
| edge `obsolete` | `supersede` |

The module's upgrade (`dms-documents-are-pages`) renames each stored document's status and owner and takes it up in its
workflow where it is. Other modules that name a document's states (qms's CAPA, plm's change order) use the new ones.
