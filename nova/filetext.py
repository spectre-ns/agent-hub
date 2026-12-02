"""The words of a stored file, as plain text.

A file's text is what a member is shown about a file without opening it: an agent asked about a document reads it
here, and a field ``from_file`` an attachment is filled with it. OpenDocument (``.odt``, ``.ods``, ``.odp``) and Word
(``.docx``) files are zip archives of XML, read with ``zipfile`` and ``xml.etree``; a plain text file (``.txt``,
``.csv``, ``.md``, any ``text/*``) is its own text, and so is a bank's OFX export (:func:`csv_type` and
:func:`ofx_type` say a file is one by its bytes); a PDF's words are its text layer, read with pypdf (the one place
the hub uses it), from at most :data:`MAX_PAGES` pages. A PDF with no text layer (a scan) and a picture have no text
here: :func:`text_of` returns None and the caller says "text not available". A picture is for a model that can see
(:func:`picture_type`), and so are a scan's pages (:func:`page_pictures`): each page's picture taken out of the PDF as
it is kept there (a JPEG as it is, other pixels made into a PNG here), for a model on the premises to read. Nothing
here renders a page: a picture in an encoding read nowhere here (a fax's, JBIG2, JPEG 2000) is a page no model reads,
and the caller says so.

Nothing here runs or follows what a file says: no entities, no external references (a file declaring a DTD is not
read), and no more than :data:`MAX_XML` bytes of XML are inflated, so a small archive cannot grow without end. A PDF
is only read for its text and its pages' pictures: no scripts, forms or attachments in it are opened, and any error
reading it is "no text" (or "no pages").
"""

from __future__ import annotations

import io
import re
import struct
import zipfile
import zlib
import xml.etree.ElementTree as ET

MAX_XML = 20 * 1024 * 1024  # bytes of XML inflated from one archive
MAX_TEXT = 200_000  # characters handed on; the rest is cut, and said to be
MAX_PAGES = 50  # pages of a PDF read for their words
MAX_PICTURE = 10 * 1024 * 1024  # bytes of a picture shown to a model
MAX_PIXELS = 40_000_000  # pixels of one page's picture made into a PNG here (a page scanned at 600 dpi is 34 million)
PDF = "application/pdf"
PICTURES = (("image/png", b"\x89PNG\r\n\x1a\n"), ("image/jpeg", b"\xff\xd8\xff"))
PLAIN = {"txt", "csv", "tsv", "md", "markdown", "text"}
ODF = {"odt", "ods", "odp", "odg"}

_ODF_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_ODF_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def extension(name: str) -> str:
    n = (name or "").rsplit("/", 1)[-1]
    return n.rsplit(".", 1)[-1].lower() if "." in n else ""


def _xml(zf: zipfile.ZipFile, member: str):
    try:
        info = zf.getinfo(member)
    except KeyError:
        return None
    if info.file_size > MAX_XML:
        return None
    with zf.open(info) as fh:
        raw = fh.read(MAX_XML + 1)
    if len(raw) > MAX_XML or b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw:
        return None
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        return None


def _odf_text(root, marks: list | None = None) -> str:
    """Paragraphs and headings, in order; a table's cells on one line, separated by tabs. ``marks``: when given, each
    line is also appended to it as ``(heading level, text)``, level 0 for a paragraph or a table row."""
    T = "{%s}" % _ODF_TEXT
    out: list[str] = []

    def inline(el) -> str:
        s = [el.text or ""]
        for c in el:
            if c.tag == T + "s":
                s.append(" " * int(c.get(T + "c", "1") or 1))
            elif c.tag == T + "tab":
                s.append("\t")
            elif c.tag == T + "line-break":
                s.append("\n")
            elif c.tag in (T + "note", "{%s}annotation" % "urn:oasis:names:tc:opendocument:xmlns:office:1.0"):
                pass  # footnotes and comments in the file are not its text
            else:
                s.append(inline(c))
            s.append(c.tail or "")
        return "".join(s)

    def walk(el) -> None:
        for c in el:
            if c.tag in (T + "p", T + "h"):
                out.append(inline(c))
                if marks is not None:
                    level = c.get(T + "outline-level") if c.tag == T + "h" else None
                    marks.append((int(level) if level and level.isdigit() else 1 if c.tag == T + "h" else 0, out[-1]))
            elif c.tag == "{%s}table-row" % _ODF_TABLE:
                cells = ["\n".join(inline(p) for p in cell.iter() if p.tag in (T + "p", T + "h"))
                         for cell in c if cell.tag.endswith("}table-cell")]
                while cells and not cells[-1]:
                    cells.pop()
                if cells:
                    out.append("\t".join(cells))
                    if marks is not None:
                        marks.append((0, out[-1]))
            else:
                walk(c)

    walk(root)
    return "\n".join(out)


def _docx_text(root, marks: list | None = None) -> str:
    """Paragraphs in order. ``marks``: when given, each paragraph is also appended to it as ``(heading level, text)``
    (level 0 for a paragraph that is not a heading: its style says)."""
    W = "{%s}" % _W
    out: list[str] = []
    for p in root.iter(W + "p"):
        s = []
        for el in p.iter():
            if el.tag == W + "t":
                s.append(el.text or "")
            elif el.tag == W + "tab":
                s.append("\t")
            elif el.tag in (W + "br", W + "cr"):
                s.append("\n")
        out.append("".join(s))
        if marks is not None:
            style = p.find(f"{W}pPr/{W}pStyle")
            name = (style.get(W + "val") if style is not None else "") or ""
            m = re.fullmatch(r"(?i)(?:heading|titre)\s*([1-9])", name)
            marks.append((int(m.group(1)) if m else 1 if name.lower() == "title" else 0, out[-1]))
    return "\n".join(out)


def _pdf_text(data: bytes) -> str | None:
    """The text layer of the first :data:`MAX_PAGES` pages, page after page; None for a scan or a file pypdf cannot
    read (a password, a broken file)."""
    reader = _pdf(data)  # a malformed file is "no text", not a log of warnings
    if reader is None:
        return None
    try:
        pages = [p.extract_text() or "" for p in reader.pages[:MAX_PAGES]]
    except Exception:  # pypdf raises many kinds for a file it cannot read: each is "this file has no text here"
        return None
    text = "\n\n".join(p.strip() for p in pages if p.strip())
    return text or None


CSV = "text/csv"
OFX = "application/x-ofx"
MAX_TABLE = 2 * 1024 * 1024  # bytes of an exported table (a CSV, an OFX file) taken as one


def _plain_text(data: bytes) -> str | None:
    """The bytes as text, when they are text: UTF-8 (with or without its mark), else Windows-1252, as a bank's export
    in Canada is; None for anything with a NUL or a control character in it, or over :data:`MAX_TABLE`."""
    if not data or len(data) > MAX_TABLE or b"\x00" in data:
        return None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    return None if re.search(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", text) else text


def ofx_type(data: bytes) -> str | None:
    """:data:`OFX` when the bytes are an OFX (or QFX) file, as a bank exports one: its SGML header (``OFXHEADER:``)
    or an XML one with an ``<OFX>`` in it. Nothing in it is followed or run."""
    text = _plain_text(data)
    if text is None:
        return None
    head = text.lstrip()[:4096]
    return OFX if head.upper().startswith("OFXHEADER:") or (head.startswith("<?") and "<OFX>" in head.upper()) \
        else None


def csv_type(data: bytes) -> str | None:
    """:data:`CSV` when the bytes are a table of values, as a bank or a spreadsheet exports one: text, at least two
    rows of at least two values, separated by commas (or semicolons, or tabs), with most rows as wide as the first.
    Anything else (a PDF, a picture, an OFX file, a page of words) is not."""
    import csv
    text = _plain_text(data)
    if text is None or data[:5] == b"%PDF-" or ofx_type(data):
        return None
    rows = [r for r in text.splitlines() if r.strip()]
    if len(rows) < 2:
        return None
    for sep in (",", ";", "\t"):
        try:
            widths = [len(r) for r in csv.reader(rows[:200], delimiter=sep)]
        except csv.Error:
            continue
        if widths[0] >= 2 and sum(w == widths[0] for w in widths) >= 0.8 * len(widths):
            return CSV
    return None


def picture_type(data: bytes, content_type: str = "") -> str | None:
    """The picture's type (PNG, JPEG or WebP, by its first bytes, not its name) when it may be shown to a model that
    can see; None for anything else, or a picture over :data:`MAX_PICTURE`."""
    if not data or len(data) > MAX_PICTURE:
        return None
    for ctype, magic in PICTURES:
        if data.startswith(magic):
            return ctype
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _pdf(data: bytes):
    """A pypdf reader for the file, or None for one it cannot open (a password, a broken file, not a PDF)."""
    import logging
    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    if not data or data[:5] != b"%PDF-":
        return None
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            return None
        return reader
    except Exception:
        return None


def _png(width: int, height: int, depth: int, color: int, pixels: bytes, palette: bytes = b"") -> bytes:
    """A PNG of rows of pixels as a PDF keeps them (each row whole bytes, no filter): gray (0), RGB (2) or a palette
    (3)."""
    row = (width * {0: 1, 2: 3, 3: 1}[color] * depth + 7) // 8
    raw = b"".join(b"\x00" + pixels[i * row:(i + 1) * row] for i in range(height))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    return (PICTURES[0][1] + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, color, 0, 0, 0))
            + (chunk(b"PLTE", palette) if palette else b"") + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


def _space(cs):
    """``(color type, palette)`` for a PNG of pixels in this colour space: gray, RGB, or a palette of either; None for
    another (CMYK, Lab, a separation)."""
    cs = cs.get_object() if hasattr(cs, "get_object") else cs
    if cs in ("/DeviceGray", "/CalGray"):
        return 0, b""
    if cs in ("/DeviceRGB", "/CalRGB"):
        return 2, b""
    if isinstance(cs, list) and cs:
        kind = cs[0]
        if kind == "/ICCBased" and len(cs) > 1:
            n = int(cs[1].get_object().get("/N", 0))
            return {1: (0, b""), 3: (2, b"")}.get(n)
        if kind in ("/CalGray", "/CalRGB"):
            return _space(kind)
        if kind == "/Indexed" and len(cs) == 4:
            base = _space(cs[1])
            table = cs[3].get_object()
            # a stream, or a string kept as its bytes (pypdf may have read a string as words)
            table = table.get_data() if hasattr(table, "get_data") else getattr(table, "original_bytes", None) \
                or (bytes(table) if isinstance(table, bytes) else b"")
            n = int(cs[2]) + 1
            if base == (2, b"") and len(table) >= 3 * n:
                return 3, table[:3 * n]
            if base == (0, b"") and len(table) >= n:
                return 3, b"".join(bytes((b, b, b)) for b in table[:n])
    return None


def _picture_of(x) -> tuple[str, bytes] | None:
    """``(content type, bytes)`` of one image of a PDF, as a model is shown a picture; None for one no model is shown
    from here."""
    filters = x.get("/Filter")
    filters = [str(f) for f in (filters if isinstance(filters, list) else [filters] if filters else [])]
    width, height = int(x.get("/Width", 0)), int(x.get("/Height", 0))
    if width <= 0 or height <= 0:
        return None
    if filters and filters[-1] == "/DCTDecode":
        data = x.get_data()  # a JPEG, as it was scanned
        return ("image/jpeg", data) if data[:3] == b"\xff\xd8\xff" else None
    if any(f in ("/CCITTFaxDecode", "/JBIG2Decode", "/JPXDecode") for f in filters) or width * height > MAX_PIXELS:
        return None
    depth = 1 if x.get("/ImageMask") else int(x.get("/BitsPerComponent", 8))
    space = (0, b"") if x.get("/ImageMask") else _space(x.get("/ColorSpace", "/DeviceGray"))
    if space is None or depth not in (1, 2, 4, 8, 16) or (space[0] == 2 and depth < 8) or (space[0] == 3 and depth > 8):
        return None
    color, palette = space
    pixels = x.get_data()
    row = (width * (3 if color == 2 else 1) * depth + 7) // 8
    if len(pixels) < row * height:
        return None
    decode = [float(v) for v in x.get("/Decode") or []]
    if color == 0 and decode[:2] == [1.0, 0.0]:  # drawn the other way round: white is 0
        pixels = bytes(255 - b for b in pixels[:row * height]) if depth == 8 else bytes(
            b ^ 0xFF for b in pixels[:row * height])
    return "image/png", _png(width, height, depth, color, pixels, palette)


def _images(resources, seen: set, depth: int = 0) -> list:
    """The images a page draws, and those in the forms it draws (a scanner may wrap its page in one)."""
    out = []
    xobjects = (resources or {}).get("/XObject") if resources else None
    for ref in (xobjects.get_object() if xobjects is not None else {}).values():
        x = ref.get_object()
        if id(x) in seen:
            continue
        seen.add(id(x))
        if x.get("/Subtype") == "/Image":
            out.append(x)
        elif x.get("/Subtype") == "/Form" and depth < 3:
            out += _images(x.get("/Resources"), seen, depth + 1)
    return out


def pdf_pages(data: bytes) -> list[str] | None:
    """Each page's words (its text layer; ``""`` for a scan's page or a blank one), of a PDF's first
    :data:`MAX_PAGES` pages: as many as it has, up to that. None for a file that is not a PDF, or one pypdf cannot
    read (a password, a broken file)."""
    reader = _pdf(data) if data[:5] == b"%PDF-" else None
    if reader is None:
        return None
    try:
        return [(p.extract_text() or "").strip() for p in reader.pages[:MAX_PAGES]]
    except Exception:  # pypdf raises many kinds for a file it cannot read
        return None


def pdf_layout_pages(data: bytes) -> list[str] | None:
    """:func:`pdf_pages`, keeping each line where it is printed: spaces stand for the gaps between columns, so that a
    table (a bank statement's) keeps what each number is under."""
    reader = _pdf(data) if data[:5] == b"%PDF-" else None
    if reader is None:
        return None
    try:
        return [(p.extract_text(extraction_mode="layout") or "").rstrip() for p in reader.pages[:MAX_PAGES]]
    except Exception:  # pypdf raises many kinds for a file it cannot read
        return None


def pdf_page_count(data: bytes) -> int | None:
    """How many pages a PDF has (all of them, not only those read here); None for another file, or one pypdf cannot
    read."""
    reader = _pdf(data) if data[:5] == b"%PDF-" else None
    try:
        return len(reader.pages) if reader is not None else None
    except Exception:
        return None


def pdf_part(data: bytes, first: int, last: int) -> bytes:
    """A PDF of pages ``first`` to ``last`` (from 1) of this one, as they are: their words and pictures are not
    changed. A range the file does not have raises ValueError."""
    from pypdf import PdfWriter
    reader = _pdf(data)
    if reader is None or not 1 <= first <= last <= len(reader.pages):
        raise ValueError(f"the file has no pages {first} to {last}")
    writer = PdfWriter()
    for page in reader.pages[first - 1:last]:
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def scanned_pages(data: bytes) -> int:
    """How many of a PDF's first :data:`MAX_PAGES` pages are pictures with no words (a scan's); 0 for a file that is
    not a PDF or cannot be read. Nothing is decoded: :func:`page_pictures` takes the pictures out."""
    reader = _pdf(data)
    n = 0
    try:
        for page in (reader.pages[:MAX_PAGES] if reader is not None else ()):
            if not (page.extract_text() or "").strip() and _images(page.get("/Resources"), set()):
                n += 1
    except Exception:
        pass
    return n


def page_pictures(data: bytes) -> tuple[list[dict], list[int]]:
    """``(pictures, unread)``: the pages of a PDF that have no words of their own (a scan's), each as the picture it
    is (the largest on the page): ``{"page", "contentType", "data"}``, for a model on the premises that reads
    pictures; ``unread``, the numbers of those pages whose picture cannot be shown from here (an encoding read nowhere
    here, a colour space other than gray or RGB, over :data:`MAX_PICTURE`). Pages from 1, of the first
    :data:`MAX_PAGES`. A file that is not a PDF, or one pypdf cannot read, has none."""
    reader = _pdf(data)
    if reader is None:
        return [], []
    pictures, unread = [], []
    try:
        for n, page in enumerate(reader.pages[:MAX_PAGES], 1):
            if (page.extract_text() or "").strip():
                continue  # a page of words is read as words
            images = _images(page.get("/Resources"), set())
            if not images:
                continue  # a blank page
            x = max(images, key=lambda i: int(i.get("/Width", 0)) * int(i.get("/Height", 0)))
            try:
                got = _picture_of(x)
            except Exception:
                got = None
            if got is None or len(got[1]) > MAX_PICTURE:
                unread.append(n)
            else:
                pictures.append({"page": n, "contentType": got[0], "data": got[1]})
    except Exception:  # a page pypdf cannot read: what was read so far stands
        pass
    return pictures, unread


def text_of(data: bytes, name: str = "", content_type: str = "") -> str | None:
    """The file's words, or None when this kind of file has no text here (or it cannot be read)."""
    ext = extension(name)
    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    text = None
    if ext in ODF or ext == "docx" or ctype.startswith("application/vnd.oasis.opendocument") or \
            ctype == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except (zipfile.BadZipFile, ValueError):
            return None
        with zf:
            if ext == "docx" or "wordprocessingml" in ctype:
                root = _xml(zf, "word/document.xml")
                text = _docx_text(root) if root is not None else None
            else:
                root = _xml(zf, "content.xml")
                body = root.find("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}body") if root is not None else None
                text = _odf_text(body) if body is not None else None
    elif data[:5] == b"%PDF-":  # by its first bytes, whatever it is called
        text = _pdf_text(data)
    elif ext in PLAIN or ext in ("ofx", "qfx") or ctype.startswith("text/") or ctype == OFX:
        if b"\x00" in data[:8192]:
            return None
        text = data.decode("utf-8-sig", errors="replace")
    if text is None:
        return None
    text = re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n")).strip()
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "\n[the rest of the file is not shown]"
    return text


# ---------------------------------------------------------------------------------------------- words with their place
MAX_INDEX_PAGES = 400  # pages of a PDF read for an index of its words (``text_of`` reads :data:`MAX_PAGES`)
MAX_INDEX_CHARS = 2_000_000  # characters of one file taken for an index; the rest is cut, and said to be
_MD_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t#]*$")


def markdown_blocks(text: str) -> list[dict]:
    """Text with ``#`` headings as blocks, in order: ``{"text", "level"}``, level 0 for a paragraph (a run of lines
    with no blank line between them) and 1 to 6 for a heading. A line inside a fenced block is a paragraph's."""
    out, para, fenced = [], [], False

    def flush():
        if para:
            out.append({"text": "\n".join(para).strip(), "level": 0})
            para.clear()
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        m = None if fenced else _MD_HEADING.match(line)
        if m:
            flush()
            out.append({"text": m.group(2).strip(), "level": len(m.group(1))})
        elif not line.strip() and not fenced:
            flush()
        else:
            para.append(line.rstrip())
    flush()
    return [b for b in out if b["text"]]


def blocks_of(data: bytes, name: str = "", content_type: str = "") -> dict | None:
    """A file's words in the order of the file, with their place: ``{"blocks": [{"text", "level", "page"}], "pages":
    n or None, "cut": whether the end was left out}``. ``level`` is 0 for a paragraph and 1 to 9 for a heading (a Word
    heading style, an OpenDocument heading, a ``#`` line); ``page`` is a PDF's page (from 1), None for a file that has
    none. A PDF is read to :data:`MAX_INDEX_PAGES` pages, any file to :data:`MAX_INDEX_CHARS` characters. None when
    the file has no text here (a picture, a scan, a kind not read), as :func:`text_of`. What is in the file is only
    read: nothing is run or followed (see the top of this module)."""
    ext = extension(name)
    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    blocks: list[dict] = []
    pages = None
    cut = False
    if ext in ODF or ext == "docx" or ctype.startswith("application/vnd.oasis.opendocument") or \
            ctype == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except (zipfile.BadZipFile, ValueError):
            return None
        marks: list = []
        with zf:
            if ext == "docx" or "wordprocessingml" in ctype:
                root = _xml(zf, "word/document.xml")
                if root is None:
                    return None
                _docx_text(root, marks)
            else:
                root = _xml(zf, "content.xml")
                body = root.find("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}body") if root is not None else None
                if body is None:
                    return None
                _odf_text(body, marks)
        blocks = [{"text": t.strip(), "level": lv, "page": None} for lv, t in marks if t.strip()]
    elif data[:5] == b"%PDF-":
        reader = _pdf(data)
        if reader is None:
            return None
        try:
            pages = len(reader.pages)
            for n, page in enumerate(reader.pages[:MAX_INDEX_PAGES], 1):
                text = (page.extract_text() or "").strip()
                for para in re.split(r"\n[ \t]*\n", text):
                    if para.strip():
                        blocks.append({"text": para.strip(), "level": 0, "page": n})
            cut = pages > MAX_INDEX_PAGES
        except Exception:  # pypdf raises many kinds for a file it cannot read: each is "this file has no text here"
            return None
    elif ext in PLAIN or ctype.startswith("text/"):
        if b"\x00" in data[:8192]:
            return None
        text = data.decode("utf-8-sig", errors="replace")
        blocks = [{**b, "page": None} for b in markdown_blocks(text)]
    else:
        return None
    if not blocks:
        return None
    total = 0
    for i, b in enumerate(blocks):
        total += len(b["text"])
        if total > MAX_INDEX_CHARS:
            blocks, cut = blocks[:i], True
            break
    return {"blocks": blocks, "pages": pages, "cut": cut}
