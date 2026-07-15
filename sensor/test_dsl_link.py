"""The parser is the DSL side's only reach into the secure zone — test that
it accepts only well-formed frames and rejects everything else."""
from dsl_link import encode_frame, parse_frame, MAX_LINE


def test_round_trip():
    line = encode_frame("down", "up", 42).decode()
    assert parse_frame(line) == ("down", "up", 42)


def test_rejects_bad_checksum():
    good = encode_frame("up", "up", 1).decode().strip()
    body, ck = good.rsplit(":", 1)
    tampered = f"{body}:{'00' if ck != '00' else '01'}"
    assert parse_frame(tampered) is None


def test_rejects_unknown_status_token():
    assert parse_frame("DSL:pwned:up:1:aa") is None


def test_rejects_wrong_field_count_and_tag():
    assert parse_frame("DSL:up:up:1") is None
    assert parse_frame("XXX:up:up:1:aa") is None


def test_rejects_overlong_line():
    assert parse_frame("DSL:up:up:" + "9" * MAX_LINE + ":aa") is None


def test_rejects_non_numeric_fields():
    assert parse_frame("DSL:up:up:notaseq:aa") is None
    assert parse_frame("DSL:up:up:1:zz") is None


def test_never_raises_on_garbage():
    for junk in ("", "\x00\x00", "::::", "DSL", "\n", "a" * 200):
        assert parse_frame(junk) is None
