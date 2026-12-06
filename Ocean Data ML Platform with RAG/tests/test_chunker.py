from app.retrieval.chunker import chunk_text


def test_empty_text_yields_no_chunks():
    assert chunk_text("") == []


def test_text_shorter_than_the_window_is_one_chunk():
    assert chunk_text("short", chunk_size=600) == ["short"]


def test_chunks_are_capped_at_the_window_size():
    chunks = chunk_text("x" * 1500, chunk_size=600, chunk_overlap=100)

    assert all(len(c) <= 600 for c in chunks)
    assert len(chunks) == 3


def test_consecutive_chunks_overlap_by_the_requested_amount():
    text = "".join(str(i % 10) for i in range(1500))
    chunks = chunk_text(text, chunk_size=600, chunk_overlap=100)

    assert chunks[0][-100:] == chunks[1][:100]
    assert chunks[1][-100:] == chunks[2][:100]


def test_chunks_cover_the_whole_text():
    text = "".join(str(i % 10) for i in range(1500))
    chunks = chunk_text(text, chunk_size=600, chunk_overlap=100)

    rebuilt = chunks[0]
    for chunk in chunks[1:]:
        rebuilt += chunk[100:]

    assert rebuilt == text


def test_overlap_at_least_the_window_still_terminates():
    # start advances by max(1, chunk_size - chunk_overlap), so a mis-specified
    # overlap degrades to a one-character step instead of looping forever.
    chunks = chunk_text("abcdef", chunk_size=3, chunk_overlap=5)

    assert len(chunks) == 6
    assert chunks[0] == "abc"
