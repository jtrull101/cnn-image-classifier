"""Cursors are opaque to clients and strictly checked when they come back."""

import pytest

from img_classifier_api.pagination import (
    InvalidCursorError,
    decode_cursor,
    decode_page_cursor,
    encode_cursor,
    page_by_name,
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


_NAMES = ["delta", "alpha", "echo", "charlie", "bravo"]  # deliberately unsorted


def _page(cursor: str | None = None, limit: int = 2, skip: int = 0) -> tuple[list[str], str | None]:
    items, next_cursor = page_by_name(_NAMES, str, limit, cursor, skip)
    return list(items), next_cursor


def test_a_page_is_sorted_by_name_and_has_a_cursor_while_more_remain() -> None:
    items, next_cursor = _page()
    assert items == ["alpha", "bravo"]
    assert next_cursor is not None


def test_following_the_cursors_visits_every_item_once_in_order() -> None:
    """Reject a repeated or missing page at the first incorrect boundary."""
    expected = sorted(_NAMES)
    limit = 2
    seen: list[str] = []
    cursor: str | None = None
    for offset in range(0, len(expected), limit):
        items, cursor = _page(cursor, limit=limit)
        assert items == expected[offset : offset + limit]
        assert (cursor is not None) == (offset + limit < len(expected))
        seen += items
    assert seen == expected


@pytest.mark.parametrize(
    ("limit", "expected_cursor_is_none"),
    [
        pytest.param(5, True, id="limit-equals-count"),
        pytest.param(6, True, id="limit-above-count"),
        pytest.param(4, False, id="one-item-left"),
    ],
)
def test_the_last_page_has_no_cursor(limit: int, expected_cursor_is_none: bool) -> None:
    _, next_cursor = _page(limit=limit)
    assert (next_cursor is None) is expected_cursor_is_none


def test_an_empty_list_gives_an_empty_page_without_a_cursor() -> None:
    items, next_cursor = page_by_name([], str, 10, None, 0)
    assert (list(items), next_cursor) == ([], None)


def test_the_page_after_a_cursor_survives_the_removal_of_the_item_it_named() -> None:
    _, cursor = _page()  # ends at bravo
    names = [name for name in _NAMES if name != "bravo"]
    items, _ = page_by_name(names, str, 2, cursor, 0)
    assert list(items) == ["charlie", "delta"]


def test_the_page_after_a_cursor_includes_items_added_after_the_last_seen_one() -> None:
    _, cursor = _page()
    items, _ = page_by_name([*_NAMES, "bravo2"], str, 2, cursor, 0)
    assert list(items) == ["bravo2", "charlie"]


def test_skip_without_a_cursor_still_works_for_old_clients() -> None:
    items, _ = _page(skip=3)
    assert items == ["delta", "echo"]


def test_a_cursor_with_skip_is_refused() -> None:
    _, cursor = _page()
    with pytest.raises(InvalidCursorError):
        page_by_name(_NAMES, str, 2, cursor, 1)


def test_a_cursor_with_the_wrong_shape_is_refused() -> None:
    with pytest.raises(InvalidCursorError):
        page_by_name(_NAMES, str, 2, encode_cursor("a", "b"), 0)


@pytest.mark.parametrize("name", ["a" * 253, "é" * 127, "猫" * 85], ids=["ascii", "accent", "cjk"])
def test_long_names_continue_after_removal(name: str) -> None:
    """A cursor emitted for any filesystem name must remain usable after removal."""
    following = "😀"
    page, cursor = page_by_name([following, name], str, 1, None, 0)
    assert page == [name]
    assert cursor is not None
    assert page_by_name([following], str, 1, cursor, 0) == ([following], None)


@pytest.mark.parametrize("cursor", ["n", "nzz", "nff", "n61 62", "n" + "61" * 256])
def test_invalid_name_cursor(cursor: str) -> None:
    """Reject empty, malformed and oversized compact cursors."""
    with pytest.raises(InvalidCursorError, match="cursor is not valid"):
        decode_cursor(cursor, 1)


def test_name_cursor_boundary() -> None:
    """Only switch formats once JSON exceeds the cursor limit."""
    name = "a" * 252
    assert page_by_name([name, "z"], str, 1, None, 0)[1] == encode_cursor(name)
    longer = name + "b"
    assert page_by_name([longer, "z"], str, 1, None, 0)[1] == "n" + longer.encode().hex()
