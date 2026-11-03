from architect.audio.textnorm import SentenceBuffer, normalize_for_speech, split_sentences


def test_normalize_strips_markdown_and_code():
    text = "# Plan\nUse **Kokoro** and `faster-whisper`.\n\n```python\nprint('x')\n```"
    result = normalize_for_speech(text)
    assert "Kokoro" in result
    assert "faster-whisper" in result
    assert "#" not in result
    assert "**" not in result
    assert "```" not in result
    assert "print" not in result


def test_normalize_replaces_links_and_expands_times():
    result = normalize_for_speech("See [docs](https://example.com) at 4 PM or https://x.test")
    assert "docs" in result
    assert "https://" not in result
    assert "4 P.M." in result
    assert "a link" in result


def test_normalize_collapses_whitespace_and_ampersand():
    result = normalize_for_speech("Hello\n\n\nworld   &   friends\t")
    assert result == "Hello world and friends"


def test_split_sentences_basic():
    assert split_sentences("One. Two! Three?") == ["One.", "Two!", "Three?"]


def test_split_sentences_keeps_abbreviations_together():
    sentences = split_sentences("Dr. Smith arrived at 4 p.m. sharp. He left later.")
    assert sentences == ["Dr. Smith arrived at 4 p.m. sharp.", "He left later."]


def test_split_sentences_handles_latin_abbreviations():
    sentences = split_sentences("Use e.g. this one. Then stop.")
    assert sentences == ["Use e.g. this one.", "Then stop."]


def test_sentence_buffer_streams_complete_sentences():
    buffer = SentenceBuffer()
    assert buffer.feed("Hello. How are") == ["Hello."]
    assert buffer.feed(" you doing? I am") == ["How are you doing?"]
    assert buffer.flush() == ["I am"]


def test_sentence_buffer_splits_very_long_text_at_a_clause():
    buffer = SentenceBuffer(max_chars=40)
    sentences = buffer.feed("word, " * 20)
    assert sentences
    assert all(len(sentence) <= 60 for sentence in sentences)
