"""Extract bounded PDF text from stdin in a separate local process."""
import io
import json
import logging
import sys


def main():
    logging.disable(logging.CRITICAL)
    try:
        from pypdf import PdfReader
        data = sys.stdin.buffer.read(2097153)
        if len(data) > 2097152 or not data.startswith(b"%PDF-"):
            result = {"status": "invalid_pdf"}
        else:
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted:
                result = {"status": "encrypted_pdf"}
            elif len(reader.pages) > 100:
                result = {"status": "page_limit_exceeded"}
            else:
                parts = []
                count = 0
                for page in reader.pages:
                    text = page.extract_text() or ""
                    count += len(text)
                    if count > 1000000:
                        break
                    parts.append(text)
                result = ({"status": "text_limit_exceeded"} if count > 1000000 else
                          {"status": "parsed" if count else "no_text", "pages": len(reader.pages), "text": "\n".join(parts)})
    except ImportError:
        result = {"status": "parser_not_installed"}
    except Exception:
        result = {"status": "invalid_pdf"}
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
