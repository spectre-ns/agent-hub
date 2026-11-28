"""A scan (a PDF whose pages are pictures, with no words) is read here, page by page, by a model on the premises:
each page's picture is taken out of the file (``filetext.page_pictures``), and what cannot be is said, not guessed.
Nothing leaves this machine."""
import struct
import zlib

from practicehub import filetext, models
from practicehub.pdf import render

W, H = 40, 30


def scanned_pdf(pages) -> bytes:
    """A PDF of letter pages, each drawing one picture: ``pages`` is ``[(entries, stream)]``, the image's dictionary
    entries (as PDF says them) and its stream's bytes; ``None`` for a page with words and no picture."""
    objs = []

    def add(b):
        objs.append(b)
        return len(objs)

    cat, root = add(None), add(None)
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    kids = []
    for page in pages:
        if page is None:
            content = b"BT /F1 12 Tf 72 700 Td (Statement of Remuneration Paid) Tj ET"
            res = b"<< /Font << /F1 %d 0 R >> >>" % font
        else:
            entries, stream = page
            im = add(b"<< /Type /XObject /Subtype /Image " + entries.encode() + b" /Length %d >>\nstream\n"
                     % len(stream) + stream + b"\nendstream")
            content = b"q 612 0 0 792 0 0 cm /Im0 Do Q"
            res = b"<< /XObject << /Im0 %d 0 R >> >>" % im
        c = add(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] /Resources " % root + res
                        + b" /Contents %d 0 R >>" % c))
    objs[cat - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % root
    objs[root - 1] = (b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids)
                      + b"] /Count %d >>" % len(kids))
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, cat, x)


def flate(entries: str, pixels: bytes):
    return (f"/Width {W} /Height {H} {entries} /Filter /FlateDecode", zlib.compress(pixels))


GRAY = flate("/ColorSpace /DeviceGray /BitsPerComponent 8", bytes((x * 6) % 256 for _ in range(H) for x in range(W)))
RGB = flate("/ColorSpace /DeviceRGB /BitsPerComponent 8",
            bytes(v for y in range(H) for x in range(W) for v in (x * 6 % 256, y * 8 % 256, 100)))
JPEG = ("/Width 8 /Height 8 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode", b"\xff\xd8\xff\xe0fake")
PALETTE = flate("/ColorSpace [/Indexed /DeviceRGB 3 <ff000000ff000000ffffffff>] /BitsPerComponent 8",
                bytes(x % 4 for _ in range(H) for x in range(W)))
MASK = flate("/ImageMask true", bytes(0b10101010 for _ in range(H) for _ in range((W + 7) // 8)))
FAX = (f"/Width {W} /Height {H} /ColorSpace /DeviceGray /BitsPerComponent 1 /Filter /CCITTFaxDecode", b"xx")
CMYK = flate("/ColorSpace /DeviceCMYK /BitsPerComponent 8", bytes(W * H * 4))


def png_rows(data: bytes) -> tuple[tuple, bytes]:
    """A PNG's header and its rows, each chunk's check sum checked."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    i, head, idat = 8, None, b""
    while i < len(data):
        n, = struct.unpack(">I", data[i:i + 4])
        kind, body = data[i + 4:i + 8], data[i + 8:i + 8 + n]
        assert struct.unpack(">I", data[i + 8 + n:i + 12 + n])[0] == zlib.crc32(kind + body) & 0xffffffff
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        i += 12 + n
    return head, zlib.decompress(idat)


def test_each_page_of_a_scan_is_a_picture_taken_out_of_it_and_one_that_cannot_be_is_said():
    doc = scanned_pdf([None, GRAY, RGB, JPEG, PALETTE, MASK, FAX, CMYK])
    assert filetext.text_of(doc, "scan.pdf") == "Statement of Remuneration Paid"  # the page with words has its words
    assert filetext.scanned_pages(doc) == 7
    pages, unread = filetext.page_pictures(doc)
    assert [(p["page"], p["contentType"]) for p in pages] == [
        (2, "image/png"), (3, "image/png"), (4, "image/jpeg"), (5, "image/png"), (6, "image/png")]
    assert unread == [7, 8]  # a fax's picture, and CMYK, are read nowhere here: said, not guessed
    by = {p["page"]: p["data"] for p in pages}
    assert by[4] == JPEG[1]  # a JPEG goes as it is
    for page, (head, rows, width) in {2: ((W, H, 8, 0), GRAY, W), 3: ((W, H, 8, 2), RGB, W * 3),
                                      5: ((W, H, 8, 3), PALETTE, W), 6: ((W, H, 1, 0), MASK, (W + 7) // 8)}.items():
        got, raw = png_rows(by[page])
        assert got[:4] == head and filetext.picture_type(by[page]) == "image/png"
        assert len(raw) == H * (width + 1) and all(raw[r * (width + 1)] == 0 for r in range(H))
    assert png_rows(by[5])[1][1:5] == bytes([0, 1, 2, 3])  # a palette's colour numbers, with its palette


def test_a_pdf_with_words_or_not_a_pdf_has_no_page_to_read():
    words = render("T4", "T4 2025 Box 14 61,250.00")
    assert filetext.scanned_pages(words) == 0 and filetext.page_pictures(words) == ([], [])
    assert filetext.scanned_pages(b"not a pdf") == 0 and filetext.page_pictures(b"not a pdf") == ([], [])


READING = {"forms": [{"says": ["T4"], "fields": ["14", "22"]}]}


def test_a_scan_s_pages_are_read_one_by_one_and_its_words_and_form_are_the_file_s():
    """The gateway reads each page's picture with the reading model: the file's words are its pages', page after
    page, each after a line [page N] (so what is read says which page is which), and its form's fields are read from
    the first page that is the form."""
    asked = []

    class Reader:
        external = False

        def read(self, model, prompt, pictures, ctx):
            page = pictures[0]["page"]
            asked.append((page, ctx["keys"]))
            if ctx["keys"]:
                return '{"14": "61,250.00", "22": "9,180.00"}'
            return {1: "Cover letter from Acme", 2: "T4 2025 Box 14 61,250.00 Box 22 9,180.00",
                    3: "T4 page two, Box 14 again"}[page]

    gw = models.ModelGateway(None)
    gw.backends["ollama"] = Reader()
    agent = {"id": "documents-agent", "profile": {"model": "ollama/qwen3.5:4b", "reading_model": "ollama/glm-ocr"}}
    ctx = {"step": {"id": "read", "skill": "slip-extract"}, "skill": {"reading": READING},
           "context": {"file:file": {"name": "scan.pdf", "contentType": "application/pdf", "pages": 3}}}
    pics = [{"name": f"scan.pdf, page {n}", "contentType": "image/png", "data": b"p", "of": "file:file", "page": n}
            for n in (1, 2, 3)]
    got, left = gw.read(agent, ctx, pics)
    reading = got["context"]["file:file"]["reading"]
    assert reading["words"] == ("[page 1]\nCover letter from Acme\n\n[page 2]\nT4 2025 Box 14 61,250.00 Box 22 "
                                "9,180.00\n\n[page 3]\nT4 page two, Box 14 again")
    assert reading["fields"] == {"14": "61,250.00", "22": "9,180.00"} and reading["by"] == "ollama/glm-ocr"
    assert asked == [(1, None), (2, None), (2, ["14", "22"]), (3, None)]  # the form read once, from page 2
    assert left == []


def test_a_reading_model_off_the_premises_is_refused_and_an_agent_answered_off_them_reads_nothing():
    gw = models.ModelGateway(None, allow_external=True)
    ctx = {"step": {"id": "read"}, "skill": {"reading": READING}, "context": {"file:file": {"name": "t4.png"}}}
    pic = [{"name": "t4.png", "contentType": "image/png", "data": b"p", "of": "file:file"}]
    away = {"id": "a", "profile": {"model": "ollama/qwen3.5:4b", "reading_model": "anthropic/claude-sonnet-5-5"}}
    try:
        gw.read(away, ctx, pic)
        raise AssertionError("read off the premises")
    except models.NotAllowed as exc:
        assert "a document is read here" in str(exc)
    answered_away = {"id": "a", "profile": {"model": "anthropic/claude-opus-5-5", "reading_model": "ollama/glm-ocr"}}
    assert gw.read(answered_away, ctx, pic) == (ctx, pic)


ECHO_READING = {"words": "text", "forms": [{"says": ["T4"], "fields": ["year", "box_14_employment_income",
                                                                    "box_10_province", "box_22_tax"],
                                            "answer": {"year": "year", "amount": "box_14_employment_income",
                                                       "tax_deducted": "box_22_tax",
                                                       "boxes": {"10": "box_10_province"}}}]}
ECHO_FIELDS = [{"name": "year", "type": "number", "required": True}, {"name": "amount", "type": "decimal",
                                                                      "label": "Amount", "required": True},
               {"name": "tax_deducted", "type": "decimal", "label": "Tax deducted"}, {"name": "boxes", "type": "text"}]


def _read(fields):
    return {"file:file": {"name": "t4.pdf", "reading": {"by": "ollama/glm-ocr", "words": "T4 2025", "fields": fields}}}


def test_a_box_read_with_its_own_number_before_it_is_given_without_the_number():
    """A scan that prints each box's number before its amount ("Employment income 14 64,500.00") is read by GLM-OCR
    with the number in the value: the number the key names is dropped, and an amount whole is never touched."""
    assert models.unechoed("box_14_employment_income", "14 64,500.00") == "64,500.00"
    assert models.unechoed("box_10_province", "10 NS") == "NS"
    assert models.unechoed("box_16A_second_cpp", "16a 120.00") == "120.00"
    assert models.unechoed("box_14_employment_income", "64,500.00") == "64,500.00"
    assert models.unechoed("box_14_employment_income", "14") == "14"  # an amount whole (box 14 holding 14.00)
    assert models.unechoed("year", "2025") == "2025" and models.unechoed("box_22_tax", "18 900.00") == "18 900.00"
    ctx = {"skill": {"reading": ECHO_READING}, "fields": ECHO_FIELDS}
    given, cannot = models.read_answer(ctx, _read({"year": "2025", "box_14_employment_income": "14 64,500.00",
                                                   "box_22_tax": "22 12,400.00", "box_10_province": "10 NS"}))
    assert given == {"year": "2025", "amount": "64,500.00", "tax_deducted": "12,400.00", "boxes": "10: NS"}
    assert cannot == []


def test_a_number_read_as_something_that_is_not_one_goes_to_a_person_without_asking_the_model():
    """A value given as read cannot be answered again: asked twice, a model would be refused twice. It goes to a
    person at once, saying what was read."""
    ctx = {"skill": {"reading": ECHO_READING}, "fields": ECHO_FIELDS}
    given, cannot = models.read_answer(ctx, _read({"year": "2025", "box_14_employment_income": "sixty-four"}))
    assert cannot == ["Amount is read from the picture's box_14_employment_income, read as 'sixty-four', which is "
                      "not a number"]
    asked = []

    class Answerer:
        external = False

        def __call__(self, *a, **k):
            asked.append(a)
            raise AssertionError("asked")

    gw = models.ModelGateway(None)
    gw.backends["ollama"] = Answerer()
    agent = {"id": "documents-agent", "profile": {"model": "ollama/qwen3.5:4b", "reading_model": "ollama/glm-ocr"}}
    out = gw.answer(agent, {**ctx, "step": {"id": "extract", "title": "Read", "kind": "task"}, "context": _read(
        {"year": "2025", "box_14_employment_income": "sixty-four"}), "schema": {"type": "object", "properties": {}}})
    assert out["escalate"] and "read as 'sixty-four'" in out["reason"] and asked == []


def test_a_box_every_such_form_has_left_out_is_asked_for_alone_and_one_read_from_another_box_is_not_taken():
    """GLM-OCR asked 25 keys at once left out a T4's boxes 24 and 26; asked for those alone, it read them. Asked for
    all it left out, it filled boxes the slip does not have: box 16A with box 16's amount, its number and all, which
    says where it was read from."""
    reading = {"words": "text", "forms": [{
        "says": ["T4"], "fields": ["year", "box_14_income", "box_16_cpp", "box_16A_cpp2", "box_24_ei", "box_26_cpp"],
        "always": ["box_14_income", "box_24_ei", "box_26_cpp"],
        "answer": {"year": "year", "amount": "box_14_income",
                   "boxes": {"16": "box_16_cpp", "16A": "box_16A_cpp2", "24": "box_24_ei", "26": "box_26_cpp"}}}]}
    asked = []

    class Reader:
        external = False

        def read(self, model, prompt, pictures, ctx):
            asked.append(ctx["keys"])
            if ctx["keys"] is None:
                return "T4 2025 Employment income 14 64,500.00"
            if len(ctx["keys"]) > 2:  # the slip has no box 16A: its 16 is read into it, with its number
                return '{"year": "2025", "box_14_income": "14 64,500.00", "box_16_cpp": "16 3,629.50", ' \
                       '"box_16A_cpp2": "16 3,629.50"}'
            return '{"box_24_ei": "24 64,500.00", "box_26_cpp": "26 64,500.00"}'

    gw = models.ModelGateway(None)
    gw.backends["ollama"] = Reader()
    agent = {"id": "documents-agent", "profile": {"model": "ollama/qwen3.5:4b", "reading_model": "ollama/glm-ocr"}}
    ctx = {"step": {"id": "read"}, "skill": {"reading": reading}, "context": {"file:file": {"name": "t4.png"}},
           "fields": [{"name": "year", "type": "number"}, {"name": "amount", "type": "decimal", "required": True},
                      {"name": "boxes", "type": "text"}]}
    got, _ = gw.read(agent, ctx, [{"name": "t4.png", "contentType": "image/png", "data": b"p", "of": "file:file"}])
    assert asked == [None, reading["forms"][0]["fields"], ["box_24_ei", "box_26_cpp"]]  # only the two, alone
    assert got["context"]["file:file"]["reading"]["fields"]["box_16A_cpp2"] == "16 3,629.50"  # kept as read
    given, cannot = models.read_answer(got, models.read_files(got))
    assert given == {"year": "2025", "amount": "64,500.00", "boxes": "16: 3,629.50\n24: 64,500.00\n26: 64,500.00"}
    assert cannot == []
    assert models.read_elsewhere("box_16A_cpp2", "16 3,629.50", ["box_16_cpp", "box_16A_cpp2"])
    assert not models.read_elsewhere("box_16_cpp", "16 3,629.50", ["box_16_cpp", "box_16A_cpp2"])
    assert not models.read_elsewhere("box_16A_cpp2", "16", ["box_16_cpp", "box_16A_cpp2"])  # an amount whole


def test_a_form_s_always_names_its_own_fields():
    from practicehub.pack import parse_reading
    out = [{"name": "text", "type": "text"}, {"name": "amount", "type": "decimal"}]
    ok, problems = parse_reading({"words": "text", "form": [{"says": ["T4"], "fields": ["a", "b"], "always": ["a"]}]},
                                 out)
    assert problems == [] and ok["forms"][0]["always"] == ["a"]
    _, problems = parse_reading({"words": "text", "form": [{"says": ["T4"], "fields": ["a"], "always": ["c"]}]}, out)
    assert problems == ["reading.form 1: always lists some of its fields, the ones every such document has"]
