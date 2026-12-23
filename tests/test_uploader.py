import pytest

import uploader


class FakeEncoding:
    """Every character is one token, so tests can choose exact token counts."""

    def encode(self, text):
        return list(text)


@pytest.mark.parametrize(
    "tokens, chunks",
    [
        (0, 1),
        (512, 1),  # fits in one chunk
        (513, 2),  # one token over: a second chunk
        (924, 2),  # 512 + (512 - 100)
        (925, 3),
    ],
)
def test_estimate_chunks_uses_size_and_overlap(monkeypatch, tokens, chunks):
    monkeypatch.setattr(uploader, "_encoding", FakeEncoding())
    assert uploader.estimate_chunks("x" * tokens) == chunks


def test_client_needs_a_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        uploader.make_client()
