"""Cursors are opaque to clients and strictly checked when they come back."""

import pytest

from img_classifier_api.pagination import (
    InvalidCursorError,
    decode_cursor,
    decode_page_cursor,
    encode_cursor,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "parts",
    [
        pytest.param(("2026-12-14T10:00:00+00:00", "42"), id="timestamp-and-id"),
        pytest.param(("only",), id="one-part"),
        pytest.param(("with space", "ünïcode", "a/b+c="), id="awkward-characters"),
        pytest.param(("",), id="empty-part"),
    ],
)
def test_a_cursor_decodes_to_the_parts_it_was_made_from(parts: tuple[str, ...]) -> None:
    assert decode_cursor(encode_cursor(*parts), len(parts)) == parts


def test_a_cursor_is_safe_in_a_url_without_escaping() -> None:
    cursor = encode_cursor("a/b+c=", "ünïcode" * 20)
    assert cursor.isalnum()


@pytest.mark.parametrize(
    "cursor",
    [
        pytest.param("", id="empty"),
        pytest.param("!!!", id="not-hex"),
        pytest.param("6e6f74206a736f6e", id="not-json"),
        pytest.param(encode_cursor("a"), id="too-few-parts"),
        pytest.param(encode_cursor("a", "b", "c"), id="too-many-parts"),
        pytest.param("7b2261223a20317d", id="json-object-not-list"),
        pytest.param("5b312c20325d", id="json-list-of-numbers"),
        pytest.param("x" * 5000, id="oversized"),
    ],
)
def test_a_cursor_that_was_not_made_by_the_api_is_refused(cursor: str) -> None:
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor, 2)


def test_no_cursor_means_the_first_page() -> None:
    assert decode_page_cursor(None, 0, 2) is None
    assert decode_page_cursor(None, 5, 2) is None


def test_a_cursor_is_decoded_for_the_page_it_starts() -> None:
    assert decode_page_cursor(encode_cursor("a", "b"), 0, 2) == ("a", "b")


def test_a_cursor_with_a_skip_is_refused() -> None:
    with pytest.raises(InvalidCursorError, match="skip"):
        decode_page_cursor(encode_cursor("a", "b"), 1, 2)


def test_the_cursor_is_the_hex_of_a_json_list() -> None:
    assert encode_cursor("a", "b") == "5b2261222c202262225d"


@pytest.mark.parametrize("length", range(9))
def test_cursors_of_every_length_round_trip(length: int) -> None:
    assert decode_cursor(encode_cursor("x" * length), 1) == ("x" * length,)


@pytest.mark.parametrize("cursor", ["5b2261", "zz"])
def test_a_cursor_that_is_not_whole_hex_is_refused(cursor: str) -> None:
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor, 1)


def _cursor_of_length(target: int) -> str:
    for size in range(target):
        cursor = encode_cursor("x" * size)
        if len(cursor) == target:
            return cursor
    raise AssertionError(f"no cursor of length {target}")


def test_a_cursor_of_the_longest_allowed_length_is_accepted_and_one_longer_is_not() -> None:
    longest = _cursor_of_length(512)
    assert len(decode_cursor(longest, 1)[0]) > 200
    with pytest.raises(InvalidCursorError):
        decode_cursor(longest + "00", 1)


@pytest.mark.parametrize(
    "cursor",
    [
        pytest.param("", id="empty"),
        pytest.param("!!!", id="not-hex"),
        pytest.param("6e6f74206a736f6e", id="not-json"),
        pytest.param(encode_cursor("a"), id="wrong-part-count"),
        pytest.param("7b2261223a20317d", id="not-a-list"),
        pytest.param("5b312c20325d", id="not-strings"),
        pytest.param("x" * 600, id="oversized"),
    ],
)
def test_every_refusal_gives_the_same_message(cursor: str) -> None:
    with pytest.raises(InvalidCursorError) as refused:
        decode_cursor(cursor, 2)
    assert str(refused.value) == "cursor is not valid"


def test_the_skip_refusal_says_why() -> None:
    with pytest.raises(InvalidCursorError) as refused:
        decode_page_cursor(encode_cursor("a", "b"), 3, 2)
    assert str(refused.value) == "cursor cannot be combined with skip"
