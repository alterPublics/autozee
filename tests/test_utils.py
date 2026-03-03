"""Tests for scraper/utils.py — traverse_data, strip_html, decode_html_entities."""

from autozee.scraper.utils import decode_html_entities, strip_html, traverse_data


def test_strip_html_basic():
    assert strip_html("<p>Hello <b>world</b></p>") == "Hello world"


def test_strip_html_empty():
    assert strip_html("") == ""
    assert strip_html(None) is None


def test_strip_html_no_tags():
    assert strip_html("plain text") == "plain text"


def test_strip_html_nested():
    assert strip_html("<div><p>Nested <em>tags</em></p></div>") == "Nested tags"


def test_decode_html_entities_named():
    assert decode_html_entities("&amp; &lt; &gt; &quot;") == '& < > "'


def test_decode_html_entities_numeric():
    assert decode_html_entities("&#65;&#66;") == "AB"


def test_decode_html_entities_hex():
    assert decode_html_entities("&#x41;&#x42;") == "AB"


def test_decode_html_entities_passthrough():
    assert decode_html_entities("no entities here") == "no entities here"


def test_traverse_data_flat_dict():
    data = {"a": 1, "b": 2, "c": 3}
    results = traverse_data(data, lambda v, k: v if k == "b" else None)
    assert results == [2]


def test_traverse_data_nested():
    data = {"level1": {"level2": {"target": "found"}}}
    results = traverse_data(data, lambda v, k: v if k == "target" else None)
    assert results == ["found"]


def test_traverse_data_list():
    data = [{"id": 1}, {"id": 2}]
    results = traverse_data(data, lambda v, k: v if k == "id" else None)
    assert results == [1, 2]


def test_traverse_data_stops_on_match():
    """If callback returns truthy, traversal does NOT recurse into that node."""
    data = {"outer": {"inner": {"deep": "value"}}}
    # Return the inner dict when we see it — should NOT recurse further
    results = traverse_data(
        data,
        lambda v, k: v if k == "inner" else None,
    )
    assert len(results) == 1
    assert results[0] == {"deep": "value"}


def test_traverse_data_empty():
    assert traverse_data({}, lambda v, k: v) == []
    assert traverse_data([], lambda v, k: v) == []


def test_traverse_data_skips_none():
    data = {"a": None, "b": "found"}
    results = traverse_data(data, lambda v, k: v if isinstance(v, str) else None)
    assert results == ["found"]
