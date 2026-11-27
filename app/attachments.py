"""Normalize chat attachments.

Images stay inline (base64) so vision models can see them. Documents are
turned into plain text on upload and only the text is stored, which keeps the
database small and lets every model read the contents.
"""

import base64
import binascii
import io

from docx import Document
from pypdf import PdfReader

MAX_DOCS = 3
MAX_DOC_CHARS = 60_000

IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
DOC_TYPES = {
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/json",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class AttachmentError(Exception):
    pass


def is_image(attachment: dict) -> bool:
    return attachment.get("media_type") in IMAGE_TYPES


def _blob(data: str) -> bytes:
    try:
        return base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AttachmentError("The attachment data could not be decoded.") from exc


def _clip(text: str) -> str:
    text = text.strip()
    if len(text) > MAX_DOC_CHARS:
        text = text[:MAX_DOC_CHARS].rstrip() + "\n\n[Document truncated to fit the context window]"
    return text


def _extract_plain(blob: bytes) -> str:
    return blob.decode("utf-8", "replace")


def _extract_pdf(blob: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(blob))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001 - pypdf raises varied errors
                raise AttachmentError("This PDF is password-protected, so its text cannot be read.") from exc
            if reader.is_encrypted:
                raise AttachmentError("This PDF is password-protected, so its text cannot be read.")
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except AttachmentError:
        raise
    except Exception as exc:  # noqa: BLE001 - malformed PDFs raise many error types
        raise AttachmentError(f"Could not read the PDF ({exc}).") from exc
    return "\n\n".join(page for page in pages if page)


def _extract_docx(blob: bytes) -> str:
    try:
        document = Document(io.BytesIO(blob))
    except Exception as exc:  # noqa: BLE001 - python-docx raises varied errors
        raise AttachmentError(f"Could not read the Word document ({exc}).") from exc
    lines = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            lines.append("\t".join(cells))
    return "\n".join(lines)


def _extract(media_type: str, data: str) -> str:
    blob = _blob(data)
    if media_type == "application/pdf":
        return _extract_pdf(blob)
    if media_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        return _extract_docx(blob)
    return _extract_plain(blob)


def normalize(items: list[dict]) -> list[dict]:
    """Validate attachments; images pass through, documents become text."""
    normalized: list[dict] = []
    doc_count = 0
    for item in items:
        media_type = item.get("media_type", "")
        data = item.get("data", "")
        name = (item.get("name") or "").strip()[:200]
        if media_type in IMAGE_TYPES:
            attachment = {"media_type": media_type, "data": data}
            if name:
                attachment["name"] = name
            normalized.append(attachment)
            continue
        if media_type not in DOC_TYPES:
            raise AttachmentError("Unsupported attachment type.")
        doc_count += 1
        if doc_count > MAX_DOCS:
            raise AttachmentError(f"Up to {MAX_DOCS} documents per message.")
        label = name or "document"
        text = _clip(_extract(media_type, data))
        if not text:
            raise AttachmentError(f"No readable text was found in {label}.")
        normalized.append({"media_type": media_type, "name": label, "text": text})
    return normalized


def text_block(attachment: dict) -> str:
    return f"[Document: {attachment.get('name') or 'document'}]\n{attachment.get('text', '')}"
