import hashlib
from pathlib import Path

from app.ingestion.hashing import sha256_file


def test_sha256_file(tmp_path: Path):
    p = tmp_path / "sample.txt"
    p.write_text("hello")
    assert len(sha256_file(p)) == 64


def test_sha256_matches_hashlib(tmp_path: Path):
    """The manifest hashes are this project's provenance anchor and are quoted
    in the README, so they have to be real SHA256 digests rather than merely 64
    characters long."""
    p = tmp_path / "sample.txt"
    p.write_bytes(b"ocean")
    assert sha256_file(p) == hashlib.sha256(b"ocean").hexdigest()


def test_sha256_is_deterministic_and_content_sensitive(tmp_path: Path):
    """Identical bytes must hash identically regardless of filename, and a
    one-byte change must produce a different digest. Without both properties
    the manifest cannot tell you whether a re-download matches."""
    a, b, c = (tmp_path / n for n in ("a.nc", "b.nc", "c.nc"))
    a.write_bytes(b"identical payload")
    b.write_bytes(b"identical payload")
    c.write_bytes(b"identical payloaD")

    assert sha256_file(a) == sha256_file(b)
    assert sha256_file(a) != sha256_file(c)


def test_sha256_handles_a_file_larger_than_one_chunk(tmp_path: Path):
    """Chunked readers are easy to get wrong at the buffer boundary."""
    payload = b"x" * (1024 * 1024 + 7)
    p = tmp_path / "big.nc"
    p.write_bytes(payload)
    assert sha256_file(p) == hashlib.sha256(payload).hexdigest()
