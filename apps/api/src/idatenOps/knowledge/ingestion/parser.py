"""Small, safe parsers for PDF, Markdown and plain-text policy sources."""
from __future__ import annotations
from pathlib import Path
from typing import Protocol
from .models import ParsedDocument, ParsedPage, SourceFormat

class PdfPage(Protocol):
    def extract_text(self) -> str | None: ...

class PdfReaderLike(Protocol):
    pages: list[PdfPage]

class DocumentParser:
    """Parse supported file bytes. Scanned PDFs and OCR are intentionally out of scope."""
    MAX_BYTES = 20 * 1024 * 1024

    def parse(self, filename: str, content: bytes) -> ParsedDocument:
        if not filename or not filename.strip():
            raise ValueError("A source filename is required.")
        if not content:
            raise ValueError("Document content is empty.")
        if len(content) > self.MAX_BYTES:
            raise ValueError("Document exceeds the 20 MiB ingestion limit.")
        suffix = Path(filename).suffix.lower()
        if suffix == ".pdf":
            return self._parse_pdf(filename, content)
        if suffix in {".md", ".markdown"}:
            text = self._decode(content)
            return ParsedDocument(filename, SourceFormat.MARKDOWN, (ParsedPage(1, text),))
        if suffix in {".txt", ".text"}:
            text = self._decode(content)
            return ParsedDocument(filename, SourceFormat.TEXT, (ParsedPage(1, text),))
        raise ValueError("Unsupported file type. Use PDF, Markdown or TXT.")

    @staticmethod
    def _decode(content: bytes) -> str:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Text documents must use UTF-8 encoding.") from exc
        if not text.strip():
            raise ValueError("Document contains no readable text.")
        return text.replace("\x00", "")

    @staticmethod
    def _parse_pdf(filename: str, content: bytes) -> ParsedDocument:
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("Install the optional 'pypdf' dependency to parse PDF files.") from exc
        import io
        try:
            reader = PdfReader(io.BytesIO(content), strict=True)
            pages = tuple(ParsedPage(i, (page.extract_text() or "")) for i, page in enumerate(reader.pages, 1))
        except Exception as exc:
            raise ValueError("PDF could not be read. Check that it is valid and not encrypted.") from exc
        if not pages or not any(page.text.strip() for page in pages):
            raise ValueError("PDF contains no extractable text. Scanned PDFs need OCR, which is not supported.")
        return ParsedDocument(filename, SourceFormat.PDF, pages)
