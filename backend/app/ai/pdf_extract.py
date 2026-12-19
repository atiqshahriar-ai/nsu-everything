"""Parse untrusted PDFs in a bounded child process."""

import json
import sys
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.errors import Problem


def read_pages(raw):
    try:
        reader = PdfReader(BytesIO(raw), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 30:
            raise Problem(422, "unsupported_outline_pdf")
        pages = []
        total = 0
        for page in reader.pages:
            stream = page.get_contents()
            if stream and len(stream.get_data()) > 5 * 1024 * 1024:
                raise Problem(413, "outline_page_too_large")
            text = page.extract_text() or ""
            total += len(text)
            if total > 35000:
                raise Problem(413, "outline_text_too_large")
            pages.append(text)
        return pages
    except (PdfReadError, ValueError, OverflowError, RecursionError, TypeError):
        raise Problem(422, "invalid_outline_pdf") from None


def main():
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (384 * 1024 * 1024, 384 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CPU, (10, 11))
    try:
        result = {"pages": read_pages(sys.stdin.buffer.read(8 * 1024 * 1024 + 1))}
    except Problem as exc:
        result = {"error": exc.code, "status": exc.status}
    sys.stdout.write(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
