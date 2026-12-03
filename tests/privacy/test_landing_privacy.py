"""ADR-030: the public landing counts and names only public persons."""

from __future__ import annotations

import re

from pages import built, page


def founders(html: str) -> str:
    start = html.index('<ul class="founders">')
    return html[start : html.index("</ul>", start)]


def test_public_founders_count_only_public_descendants(tmp_path):
    def many_private(data, files):
        # three family-only grandchildren under the public I3: none may be counted
        for i in range(3):
            pid = f"P{i}"
            data["persons.json"].append(
                {
                    "id": pid,
                    "names": [{"lang": "en", "type": "birth", "given": f"Hidden{i}"}],
                    "sex": "unknown",
                    "visibility": "family",
                }
            )
            data["families.json"].append(
                {"id": f"FP{i}", "partners": ["I3"], "children": [pid], "visibility": "public"}
            )
        data["manifest.json"]["counts"]["persons"] += 3
        data["manifest.json"]["counts"]["families"] += 3

    site = built(tmp_path, many_private)
    public = founders(page(site, "/en/"))
    assert re.findall(r"Descendants: (\d+)", public) == ["1"]  # I3 only
    assert "Hidden" not in public
    family = founders(page(site, "/family/en/"))
    assert "Descendants: 5" in family  # I3, I4 and the three hidden ones


def test_a_parent_with_only_private_children_is_no_public_founder(tmp_path):
    public = founders(page(built(tmp_path), "/en/"))
    assert "/en/person/I6/" not in public  # I6's only child, I5, is family-only
