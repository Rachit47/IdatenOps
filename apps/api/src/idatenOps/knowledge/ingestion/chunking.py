"""Structure-aware recursive chunking with page and section provenance."""
from __future__ import annotations

import re

from idatenops.knowledge.ingestion.models import (
    DocumentChunk,
    ParsedDocument,
    SourceFormat,
)


class RecursiveChunker:
    """Split at document structure first, then sentences and word boundaries.

    ``chunk_size`` and ``overlap`` count whitespace-separated words. They are
    not model-token counts. This keeps the implementation model-independent;
    tune them against the chosen embedding model and real SOP search tests.
    """

    def __init__(self, *, chunk_size: int = 512, overlap: int = 75) -> None:
        if chunk_size < 2 or overlap < 0 or overlap >= chunk_size:
            raise ValueError(
                "Require chunk_size >= 2 and 0 <= overlap < chunk_size."
            )
        self.chunk_size = chunk_size
        self.overlap = overlap

    def split(self, document: ParsedDocument) -> tuple[DocumentChunk, ...]:
        chunks: list[DocumentChunk] = []
        for page in document.pages:
            cleaned = self._clean(page.text)
            if not cleaned:
                continue
            sections = (
                self._markdown_sections(cleaned)
                if document.source_format is SourceFormat.MARKDOWN
                else ((None, cleaned),)
            )
            for section_title, section_text in sections:
                for words in self._chunk_section(section_text):
                    if words:
                        chunks.append(
                            DocumentChunk(
                                chunk_index=len(chunks),
                                chunk_text=" ".join(words),
                                section_title=section_title,
                                page_start=page.page_number,
                                page_end=page.page_number,
                            )
                        )
        return tuple(chunks)

    @staticmethod
    def _clean(text: str) -> str:
        normalized = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
        lines = [re.sub(r"[\t ]+", " ", line).strip() for line in normalized.split("\n")]
        return "\n".join(lines)

    @staticmethod
    def _markdown_sections(text: str) -> tuple[tuple[str | None, str], ...]:
        """Group Markdown body text under each heading, preserving preface text."""
        sections: list[tuple[str | None, str]] = []
        current_title: str | None = None
        current_lines: list[str] = []

        def flush() -> None:
            body = "\n".join(current_lines).strip()
            if body:
                sections.append((current_title, body))

        for line in text.splitlines():
            match = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
            if match:
                flush()
                current_title = match.group(1).strip()[:200]
                current_lines = []
            else:
                current_lines.append(line)
        flush()
        return tuple(sections)

    def _chunk_section(self, text: str) -> tuple[list[str], ...]:
        """Pack sentences into chunks, splitting long sentences by words."""
        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
        sentences: list[list[str]] = []
        for paragraph in paragraphs or [text]:
            for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
                words = sentence.split()
                if words:
                    sentences.append(words)

        output: list[list[str]] = []
        current: list[str] = []
        contains_new_words = False
        for sentence_words in sentences:
            remaining = list(sentence_words)
            while remaining:
                available = self.chunk_size - len(current)
                if available <= 0:
                    output.append(current)
                    current = current[-self.overlap:] if self.overlap else []
                    contains_new_words = False
                    available = self.chunk_size - len(current)

                take = min(available, len(remaining))
                current.extend(remaining[:take])
                remaining = remaining[take:]
                contains_new_words = True

                if remaining:
                    output.append(current)
                    current = current[-self.overlap:] if self.overlap else []
                    contains_new_words = False
                elif len(current) == self.chunk_size:
                    output.append(current)
                    current = current[-self.overlap:] if self.overlap else []
                    contains_new_words = False

        if current and contains_new_words:
            output.append(current)
        return tuple(output)
