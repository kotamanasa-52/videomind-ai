from unittest.mock import MagicMock, patch

import pytest

from services.exceptions import DependencyError, ProcessingError
from services.export_service import generate_pdf_bytes, generate_txt_bytes
from services.summarization_service import (
    CANONICAL_SECTIONS,
    chunk_transcript,
    generate_summary_from_transcript,
    parse_summary_sections,
    resolve_ollama_model,
)


def test_chunk_transcript_splits_long_text_cleanly():
    sentence = "Local AI models preserve privacy while summarizing lectures efficiently. "
    long_text = sentence * 120  # ~8,400 chars
    chunks = chunk_transcript(long_text, max_chars=2500)
    assert len(chunks) >= 3
    assert all(len(c) <= 2500 for c in chunks)
    assert "privacy" in " ".join(chunks)


def test_parse_summary_sections_extracts_all_six_headings():
    raw = """
## Video Overview
This video introduces local speech-to-text and summarization.

## Detailed Summary
The speaker explains how FFmpeg extracts audio and Whisper transcribes it.

## Main Topics
- Audio extraction
- Local summarization

## Key Concepts
- Quantization: reduces RAM usage.

## Key Takeaways
- Keep temporary files clean.

## Conclusion
Local AI workflows are practical on 8 GB laptops.
"""
    parsed = parse_summary_sections(raw)
    titles = [s["title"] for s in parsed["sections"]]
    assert titles == CANONICAL_SECTIONS
    assert "FFmpeg" in parsed["full_text"]


def test_resolve_ollama_model_accepts_llama32_latest_alias():
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "models": [
            {"name": "llama3.2:latest", "details": {"parameter_size": "3.2B"}},
        ]
    }
    with patch("services.summarization_service.requests.get", return_value=mock_resp):
        assert resolve_ollama_model("http://127.0.0.1:11434", "llama3.2:3b") == "llama3.2:latest"


def test_resolve_ollama_model_raises_when_model_missing():
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {"models": [{"name": "nomic-embed-text:latest", "details": {}}]}
    with patch("services.summarization_service.requests.get", return_value=mock_resp):
        with pytest.raises(DependencyError) as exc_info:
            resolve_ollama_model("http://127.0.0.1:11434", "llama3.2:3b")
        assert "ollama pull llama3.2:3b" in exc_info.value.message


def test_generate_summary_from_transcript_chunked_flow():
    sample_transcript = ("Machine learning models require clean data and clear evaluation. " * 60).strip()

    with patch("services.summarization_service.resolve_ollama_model", return_value="llama3.2:3b"):
        with patch("services.summarization_service._call_ollama_generate") as mock_gen:
            mock_gen.side_effect = [
                "- Notes for chunk 1",
                "- Notes for chunk 2",
                "## Video Overview\nOverview text.\n\n## Detailed Summary\nDetail.\n\n"
                "## Main Topics\n- Topic A\n\n## Key Concepts\n- Concept A\n\n"
                "## Key Takeaways\n- Takeaway A\n\n## Conclusion\nClosing remarks.",
            ]
            res = generate_summary_from_transcript(
                transcript=sample_transcript,
                title="ML Basics",
                base_url="http://127.0.0.1:11434",
                configured_model="llama3.2:3b",
                chunk_chars=2000,
            )
            assert mock_gen.call_count == 3
            assert len(res["sections"]) == 6
            assert res["model"] == "llama3.2:3b"


def test_generate_summary_rejects_empty_transcript():
    with pytest.raises(ProcessingError):
        generate_summary_from_transcript(
            transcript="   ",
            title="Empty",
            base_url="http://127.0.0.1:11434",
            configured_model="llama3.2:3b",
        )


def test_export_pdf_and_txt_produce_valid_files():
    meta = {"title": "Intro to Python", "source_type": "upload", "duration_seconds": 95}
    summary = {
        "sections": [
            {"title": "Video Overview", "content": "Covers variables and functions."},
            {"title": "Key Takeaways", "content": "- Write clean functions.\n- Test edge cases."},
        ],
        "full_text": "Covers variables and functions.",
    }
    txt = generate_txt_bytes(meta, summary)
    assert b"VIDEOMIND AI" in txt
    assert b"Intro to Python" in txt

    pdf = generate_pdf_bytes(meta, summary)
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 500
