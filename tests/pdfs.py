"""A small PDF with text on each page, made by hand (a text layer pypdf reads), for the tests of what is read from files."""


def make_pdf(pages: list[list[str]]) -> bytes:
    """``pages``: for each page its lines of text."""
    objs = []  # object bodies, numbered from 1

    def add(body: bytes) -> int:
        objs.append(body)
        return len(objs)
    cat = add(b"")          # 1: catalog, set below
    tree = add(b"")         # 2: pages, set below
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    kids = []
    for lines in pages:
        text = b"BT /F1 11 Tf 14 TL 50 740 Td " + b" T* ".join(
            b"(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1") + b") Tj"
            for ln in lines) + b" ET"
        content = add(b"<< /Length %d >>\nstream\n" % len(text) + text + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                        b"/Resources << /Font << /F1 %d 0 R >> >> >>" % (content, font)))
    objs[cat - 1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[tree - 1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(b"%d 0 R" % k for k in kids))
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out
