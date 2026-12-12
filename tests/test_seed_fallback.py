"""Startup fallback must remain usable after priority normalization."""


def test_unknown_startup_template_falls_back_to_default(lorebook):
    rows = lorebook._normalise_items(
        [
            {
                "name": "legacy",
                "content": "legacy",
                "template": "unknown",
                "keywords": ["hi"],
            }
        ]
    )
    assert len(rows) == 1
    assert rows[0]["template"] == "default"
    assert rows[0]["priority"] == 51
    lorebook._register_entry(rows)
    assert lorebook.get("legacy").kind == "normal"
