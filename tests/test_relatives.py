"""Per-root relatives pages with kinship labels (R-11, ADR-017)."""

from __future__ import annotations

import json
import re

from pages import built, page, reader_panel

ADDED = {  # invented relatives of the root I1: id -> (sex, given name)
    "K1": ("male", "Сидор"),  # father
    "K2": ("female", "Прасковья"),  # mother
    "K3": ("male", "Лука"),  # brother
    "K4": ("male", "Фома"),  # brother's son
    "K5": ("male", "Ефим"),  # father's father
    "K6": ("male", "Кузьма"),  # father's brother
    "K7": ("female", "Ульяна"),  # his daughter
    "K8": ("male", "Тихон"),  # wife's father
}


def extended(data, files):
    for pid, (sex, given) in ADDED.items():
        data["persons.json"].append(
            {
                "id": pid,
                "names": [{"lang": "ru", "type": "birth", "given": given, "surname": "Вересков"}],
                "sex": sex,
                "visibility": "family",
            }
        )
    families = [
        (["K1", "K2"], ["I1", "K3"]),
        (["K3"], ["K4"]),
        (["K5"], ["K1", "K6"]),
        (["K6"], ["K7"]),
        (["K8"], ["I2"]),
    ]
    for n, (partners, children) in enumerate(families):
        data["families.json"].append(
            {"id": f"KF{n}", "partners": partners, "children": children, "visibility": "family"}
        )
    data["manifest.json"]["counts"]["persons"] += len(ADDED)
    data["manifest.json"]["counts"]["families"] += len(families)


def labelled(html: str) -> list[tuple[str, str]]:
    """(label, person id) of every node on the reader's tree, in band order."""
    return [
        (label, pid)
        for pid, label in re.findall(
            r'<a class="node[^"]*" href="[^"]*" data-id="([^"]+)"[^>]*>'
            r'(?:<span class="label">([^<]*)</span>)?',
            html,
        )
    ]


def test_relatives_page_labels_the_roots_relatives_in_both_languages(tmp_path):
    site = built(tmp_path, extended)
    ru = dict((pid, label) for label, pid in labelled(page(site, "/family/person/I1/")))
    assert ru == {
        "K5": "дед",
        "K1": "отец",
        "K2": "мать",
        "I1": "этот человек",
        "I2": "жена",
        "I3": "сын",
        "K3": "брат",
        "K4": "племянник",
        "K6": "дядя",
        "K7": "двоюродная сестра",
    }  # K8, the wife's father, is not on the diagram (ADR-023)
    en = page(site, "/family/en/person/I1/")
    assert dict((p, label) for label, p in labelled(en))["K6"] == "uncle"


def test_diagram_ends_on_cyclic_records(tmp_path):
    def cyclic(data, files):
        data["families.json"] += [
            {"id": "X1", "partners": ["I1"], "children": ["I1"], "visibility": "family"},
            {"id": "X2", "partners": ["I3"], "children": ["I1", "I2"], "visibility": "family"},
            {"id": "X3", "partners": ["I2"], "children": ["I2"], "visibility": "family"},
        ]
        data["manifest.json"]["counts"]["families"] += 3

    html = page(built(tmp_path, cyclic), "/family/person/I1/")
    assert ("этот человек", "I1") in labelled(html)


def claims(data, files):
    def claim(cid, status, persons, documents):
        text = {"ru": f"Утверждение {cid}.", "en": f"Claim {cid}."}
        return {
            "id": cid,
            "text": text,
            "persons": persons,
            "status": status,
            "documents": documents,
            "visibility": "family",
        }

    data["evidence.json"] += [
        claim("C3", "contradicted", ["I3"], ["D1"]),  # the root's son
        claim("C4", "unresolved", ["I2"], []),  # the root's wife
        claim("C5", "corroborated", ["I3"], []),  # supports the tree
        claim("C6", "contradicted", ["I5"], []),  # not on the root's diagram
    ]
    data["manifest.json"]["counts"]["claims"] += 4


def detail(html: str, pid: str) -> str:
    start = html.index(f'<section class="detail" id="p-{pid}">')
    return html[start : html.index("</section>", start)]


def test_unmarked_people_link_to_their_own_page(tmp_path):
    html = page(built(tmp_path), "/family/person/I1/")
    wife = re.search(r'<a class="node" href="([^"]*)" data-id="I2"', html)
    assert wife and wife[1] == "/family/person/I2/"


def test_no_legend_when_nothing_is_marked(tmp_path):
    def quiet(data, files):
        del data["narratives.json"]
        data["manifest.json"]["counts"].pop("narratives", None)
        for event in next(p for p in data["persons.json"] if p["id"] == "I6")["events"]:
            event.pop("status", None)  # records that disagree mark the tree (ADR-047)

    html = page(built(tmp_path, quiet), "/family/person/I6/")
    assert 'class="legend"' not in html
    # the panel still opens on the page's own person (ADR-058)
    assert 'id="p-I6"' in html and 'class="detail" id="p-I1"' not in html
    panel = html[html.index('id="panel"') : html.index("</aside>")]
    assert "Nothing is marked" not in panel and "нет отметок" in panel  # said, not blank


def classes(html: str, pid: str) -> list[str]:
    return re.search(rf'<a class="node([^"]*)" href="[^"]*" data-id="{pid}"', html)[1].split()


def cousin_in_question(data, files):
    extended(data, files)
    data["evidence.json"].append(
        {
            "id": "C7",
            "text": {"ru": "Утверждение C7.", "en": "Claim C7."},
            "persons": ["K7"],
            "status": "unresolved",
            "documents": [],
            "visibility": "family",
        }
    )
    data["manifest.json"]["counts"]["claims"] += 1


def test_marked_people_have_their_own_facts_doubts_first(tmp_path):
    html = page(built(tmp_path, claims), "/family/person/I1/")
    son = detail(html, "I3")  # C3 contradicted, C5 corroborated
    assert re.findall(r"Утверждение (C\d)\.", son) == ["C3", "C5"]
    assert "Семья переехала." not in son  # findings are shown once, above the tree
    assert 'href="/family/document/D1/"' in son
    assert re.findall(r"Утверждение (C\d)\.", detail(html, "I2")) == ["C4"]
    assert "Утверждение C6." not in html  # about I5, who is not on this diagram
    assert classes(html, "I3") == ["is-questioned"]
    # a marked card opens the person's page; its info link opens the panel (ADR-035)
    assert 'href="/family/person/I3/" data-id="I3" data-marks="questioned ' in html


def test_bio_is_below_the_tree_and_the_legend_in_the_panel(tmp_path):
    """ADR-071: the overview section shows the person's bio (claims), not branch narratives."""
    html = page(built(tmp_path, claims), "/family/person/I1/")
    start = html.index('<h2 id="overview">')
    assert html.index('<h2 id="diagram">') < start  # the tree first (ADR-035)
    overview = html[start : html.index("<h2", start + 1)]
    # the bio: I1's own claim C1; no narrative IDs
    assert "Пётр родился в 1850 году." in overview
    assert re.findall(r'id="finding-(N\d)"', overview) == []
    # no narratives anywhere on the person page (ADR-071)
    assert "Пётр держал мельницу." not in html and "Семья переехала." not in html
    panel = html[html.index('id="panel"') : html.index("</aside>")]
    legend = panel[panel.index('<p class="legend">') : panel.index("</p>")]
    # the fixture marks I1 new (ADR-028); new comes first
    assert re.findall(r'tag-(\w+)">[^<]+</span> (\d+)', legend) == [
        ("new", "1"),
        ("questioned", "2"),
    ]


def test_overview_precedes_documents_and_photos_on_person_page(tmp_path):
    """ADR-071: bio is first after the tree; documents and photos follow."""
    site = built(tmp_path)  # I1 has C1 (claim) and D1 (document)
    html = page(site, "/family/person/I1/")
    overview_pos = html.index('<h2 id="overview">')
    docs_pos = html.index('<h2 id="documents">')
    assert overview_pos < docs_pos  # bio before documents


def test_panel_all_facts_link_points_to_overview(tmp_path):
    """ADR-071: the panel 'All facts: N' link targets #overview."""
    html = page(built(tmp_path, claims), "/family/person/I1/")
    # I1 has claims so a "All facts" link should exist in the details store
    all_links = re.findall(r'href="([^"]+#overview)"', html)
    assert any("/person/I1/#overview" in href for href in all_links)


def fold_people(html: str) -> dict[str, list[str]]:
    """Folded groups: summary title -> person ids inside."""
    found = {}
    for part in html.split('<details class="side">')[1:]:
        summary, body = part.split("</summary>", 1)
        title = summary.replace("<summary>", "").split(":")[0]
        found[title] = re.findall(r'data-id="([^"]+)"', body.split("</details>", 1)[0])
    return found


def test_hourglass_puts_the_reader_in_the_middle_and_folds_the_rest(tmp_path):
    html = page(built(tmp_path, extended), "/family/person/I1/")
    tree = html[html.index('id="tree"') : html.index('id="panel"')]
    rows = re.findall(r'<section class="hg-(row|me)">\s*(?:<h3>([^<]*)</h3>)?', tree)
    assert [r[1] or r[0] for r in rows] == ["Дедушки и бабушки", "Родители", "me", "Дети"]
    me = tree[tree.index('<section class="hg-me">') :]
    assert re.findall(r'data-id="([^"]+)"', me.split("<details")[0]) == ["K3", "I1", "I2"]
    folds = fold_people(tree)
    assert folds == {"отец": ["K6", "K7"], "Семьи братьев и сестёр": ["K4"]}
    # everyone on the reader's tree is somewhere in the hourglass, once
    assert sorted(set(re.findall(r'data-id="([^"]+)"', tree))) == sorted(
        ["K5", "K1", "K2", "K6", "K7", "K3", "I1", "I2", "K4", "I3"]
    )


def test_a_marked_cousin_is_counted_on_her_folded_group(tmp_path):
    html = page(built(tmp_path, cousin_in_question), "/family/person/I1/")
    assert "is-questioned" in classes(html, "K7")
    assert re.search(r'<summary>отец: [^:]*: 2 · <span class="doubt">1 под вопросом</span>', html)


def shared_doubt(data, files):
    claims(data, files)
    data["evidence.json"].append(
        {
            "id": "C8",
            "text": {"ru": "Утверждение C8.", "en": "Claim C8."},
            "persons": ["I3", "I1"],
            "status": "unresolved",
            "documents": [],
            "visibility": "family",
        }
    )
    data["manifest.json"]["counts"]["claims"] += 1


def test_a_card_separates_claims_about_the_person_from_shared_ones(tmp_path):
    html = page(built(tmp_path, shared_doubt), "/family/person/I1/")
    son = detail(html, "I3")
    # the panel shows his own claims, doubts first; C8 only names him and stays on his
    # page (ADR-057, ADR-058)
    assert re.findall(r"Утверждение (C\d)\.", son) == ["C3", "C5"]
    assert '<details class="shared">' not in son
    assert 'href="/family/person/I3/#overview">Все факты: 2</a>' in son
    # a doubt shared with relatives does not mark the root, who has no doubt of his own
    assert "is-questioned" not in classes(html, "I1")


def test_choosing_a_marked_person_shows_their_facts(tmp_path):
    site = built(tmp_path, cousin_in_question)

    def panel(pid: str, other: str) -> dict:
        return reader_panel(site / "family" / "person" / pid / "index.html", other)

    # the page's own person opens in the panel when marked, without taking the focus
    result = panel("I1", "K7")
    assert result["openAtStart"] == ["/family/person/I1/"]
    assert result["focusAtStart"]
    # I3 carries no mark, and the panel still opens on him (ADR-058)
    assert panel("I3", "K7")["openAtStart"] == ["/family/person/I3/"]
    assert result["cardFollowsLink"]  # the card opens the page
    assert result["current"] == "true" and result["panelHasDetail"]
    assert "Утверждение C7." in result["panelText"] and not result["legendWhileOpen"]
    assert result["legendAfterClose"] and result["currentAfterClose"] is None
    assert result["escapeCloses"] and result["focusBack"]  # Escape, focus on the "i" again


def test_any_person_opens_on_the_same_view_as_a_reader(tmp_path):
    """ADR-032: no predefined readers; the root's brother gets the full reader view."""
    html = page(built(tmp_path, extended), "/family/person/K3/")
    tree = html[html.index('<div class="hourglass" id="tree"') : html.index('id="panel"')]
    labels = dict((pid, label) for label, pid in labelled(tree))
    assert labels["K1"] == "отец" and labels["K5"] == "дед"
    assert labels["I1"] == "брат" and labels["K4"] == "сын"
    assert 'href="/family/person/K3/report/"' in html
    assert "noindex, nofollow" in html
    # unmarked cards lead to that person's page, so the view re-centres on them
    hrefs = re.findall(r'<a class="node" href="([^"]+)" data-id="([^"]+)"', tree)
    assert hrefs and all(h == f"/family/person/{pid}/" for h, pid in hrefs)
    public = page(built(tmp_path / "p"), "/person/I3/")  # the same view, public (ADR-048)
    assert 'id="tree"' in public and "/report/" not in public


# --- Research markers and claim subjects (ADR-028) ---------------------------------------


def test_research_marks_a_person_new_with_text_and_badges(tmp_path):
    site = built(tmp_path)  # the fixture marks I1 new and C1, about I1, corrected
    html = page(site, "/family/person/I1/")
    assert "is-new" in classes(html, "I1")
    assert '<span class="tag tag-new">новое</span>' in html  # text, not colour alone
    card = detail(html, "I1")
    assert '<span class="tag tag-new">обновлено</span>' in card
    assert "по рассказам родственников, без документа" in card
    english = page(site, "/family/en/person/I1/")
    assert "updated" in english and "from the family, not documented" in english
    assert "is-new" in classes(
        page(site, "/family/person/I3/"), "I1"
    )  # on I3's own reader view too


def subject_claims(data, files):
    claims(data, files)
    data["evidence.json"] += [
        {
            "id": "C8",
            "text": {"ru": "Утверждение C8.", "en": "Claim C8."},
            "persons": ["I3", "I1"],
            "subject": ["I1"],
            "status": "unresolved",
            "documents": [],
            "visibility": "family",
        },
        {
            "id": "C9",
            "text": {"ru": "Утверждение C9.", "en": "Claim C9."},
            "persons": ["I1", "I2"],
            "subject": ["I2"],
            "research": "new",
            "status": "corroborated",
            "documents": [],
            "visibility": "family",
        },
    ]
    data["manifest.json"]["counts"]["claims"] += 2


def test_a_claims_subject_decides_whose_card_and_mark_it_is(tmp_path):
    html = page(built(tmp_path, subject_claims), "/family/person/I1/")
    assert "is-questioned" in classes(html, "I1")  # C8 is about I1, though it names I3
    assert "is-new" in classes(html, "I2")  # C9 adds a fact about I2
    assert "Утверждение C8." in detail(html, "I1") and "Утверждение C9." not in detail(html, "I1")
    assert "Утверждение C8." not in detail(html, "I3")
    assert "Утверждение C9." in detail(html, "I2")


def test_a_new_person_in_a_fold_is_not_counted_in_question(tmp_path):
    def new_cousin(data, files):
        extended(data, files)
        next(p for p in data["persons.json"] if p["id"] == "K7")["research"] = "new"

    html = page(built(tmp_path, new_cousin), "/family/person/I1/")
    assert classes(html, "K7") == ["is-new"]
    assert re.search(r"<summary>отец: [^:<]*: 2</summary>", html)  # no "in question" count


# --- Printable report (prototype; research handoff 2026-11-07-printable-reports.md) ------


def test_report_prints_without_links_or_a_photo_section(tmp_path):
    html = page(built(tmp_path, cousin_in_question), "/family/person/I1/report/")
    report = html[html.index('<article class="report">') :]
    tools = report[report.index('<p class="tools">') : report.index("</p>", report.index("tools"))]
    assert report.count("<a ") == tools.count("<a ") == 1  # back to the reader page, on screen
    # no photo section; the images are the scan C1 (corrected) cites, under C1 itself, and
    # the photo the research found of Pyotr, under him (ADR-033)
    item = re.search(r"<li>(?:(?!</li>).)*Пётр родился в 1850 году(?:(?!</li>).)*</li>", report)
    assert item and '<div class="evidence"><figure><img src="/media/' in item[0]
    assert report.count("<img") == 2
    assert "Localized(" not in html  # every label rendered as text, alt included
    assert re.search(r'<img src="/media/[^"]+" alt="Запись о рождении: Пётр Вересков">', report)
    assert "Утверждение C7." not in report  # K7 is a cousin: outside the reader's line
    assert 'data-id="K6"' in report  # the father's brother is on it
    assert 'data-id="K7"' not in report


def test_report_shows_a_pdf_cited_by_a_new_claim_as_its_first_page(tmp_path):
    from synthetic import SECRET_NAME, SECRET_PLACE, add_media, pdf_with_metadata

    def new_pdf(data, files):
        sha = add_media(data, files, pdf_with_metadata(), "application/pdf", "family", "document")
        data["documents.json"].append(
            {
                "id": "D9",
                "title": {"ru": "Письмо", "en": "Letter"},
                "media": [sha],
                "persons": ["I3"],
                "visibility": "family",
            }
        )
        data["manifest.json"]["counts"]["documents"] += 1
        data["evidence.json"].append(
            {
                "id": "C9",
                "text": {"ru": "Утверждение C9.", "en": "Claim C9."},
                "persons": ["I3"],
                "research": "new",
                "status": "single-source",
                "documents": ["D9"],
                "visibility": "family",
            }
        )
        data["manifest.json"]["counts"]["claims"] += 1

    site = built(tmp_path, new_pdf)
    report = page(site, "/family/person/I1/report/")
    src = re.findall(r'<figure><img src="(/family/media/[0-9a-f]+\.jpg)"', report)
    assert "Утверждение C9." in report[: report.index(src[0])]  # under its own claim
    assert len(src) == 1  # the letter's first page, family area only
    preview = (site / src[0].lstrip("/")).read_bytes()
    assert preview[:2] == b"\xff\xd8"
    assert SECRET_NAME.encode() not in preview and SECRET_PLACE.encode() not in preview


def test_report_quotes_a_transcription_instead_of_the_scan(tmp_path):
    def transcribed(data, files):
        data["documents.json"][0]["transcription"] = {
            "ru": "Запись о рождении Петра.",
            "en": "Entry on Pyotr's birth.",
        }

    report = page(built(tmp_path, transcribed), "/family/person/I1/report/")
    assert '<blockquote class="transcription">Запись о рождении Петра.</blockquote>' in report
    assert (
        'alt="Запись о рождении: Пётр Вересков"' not in report
    )  # no scan beside the transcription


def test_no_preview_for_a_pdf_no_report_shows(tmp_path):
    from synthetic import add_media, pdf_with_metadata

    def plain_pdf(data, files):
        sha = add_media(data, files, pdf_with_metadata(), "application/pdf", "family", "document")
        data["documents.json"].append(
            {"id": "D9", "title": {"ru": "Письмо", "en": "Letter"}, "media": [sha]}
            | {"persons": ["I3"], "visibility": "family"}
        )
        data["manifest.json"]["counts"]["documents"] += 1

    site = built(tmp_path, plain_pdf)
    assert not list((site / "family" / "media").glob("*.jpg"))  # fixture images are PNG
    assert list((site / "family" / "media").glob("*.pdf"))


def test_a_family_person_page_carries_the_panel_script_once_and_works_unmarked(tmp_path):
    def quiet(data, files):  # no claims, findings or markers: nobody is marked
        for f in ("evidence.json", "narratives.json"):
            del data[f]
        data["manifest.json"]["counts"].pop("claims", None)
        data["manifest.json"]["counts"].pop("narratives", None)
        data["persons.json"][0].pop("research", None)

    html = page(built(tmp_path, quiet), "/family/person/I1/")
    assert html.count('var panel = document.getElementById("panel");') == 1
    assert html.count("<script>") == 2  # the panel's and the pinned header's (ADR-063)
    assert 'class="legend"' not in html and html.count('class="detail"') == 1
    assert "Пока ничего не найдено" in detail(html, "I1")  # said, not blank (ADR-058)
    assert 'id="tree"' in html


# --- Contract 0.6.0 in the family area (ADR-033) ----------------------------------------


def section(html: str, sid: str) -> str:
    start = html.index(f'<h2 id="{sid}">')
    nxt = html.find("<h2", start + 1)
    return html[start : nxt if nxt != -1 else len(html)]


def test_report_shows_questions_and_texts_written_for_the_reader(tmp_path):
    site = built(tmp_path)
    pyotr = page(site, "/family/en/person/I1/report/")
    # N5, a question about I3, is on Pyotr's line; status has nothing yet
    assert "Do you remember the godfather?" in section(pyotr, "questions")
    assert "written nothing" in section(pyotr, "status")
    assert "For Maria" not in pyotr
    maria = page(site, "/family/en/person/I4/report/")
    letter = maria[maria.index('<article class="report">') : maria.index('id="legend"')]
    assert "For Maria" in letter and "The mill stood by the river." in letter


def test_crop_is_shown_with_its_original_not_as_a_photo(tmp_path):
    site = built(tmp_path)
    media = json.loads((tmp_path / "bundle" / "media.json").read_text(encoding="utf-8"))
    crop = next(m for m in media if "crop_of" in m)
    for prefix in ("/family/en", "/en"):
        photos = page(site, f"{prefix}/photos/")
        assert photos.count(f'<li><a href="{prefix}/photo/') == 2  # family photo, portrait
        assert f"/photo/{crop['sha256']}/" not in photos
        assert not (site / prefix.strip("/") / "photo" / crop["sha256"]).exists()
        original = page(site, f"{prefix}/photo/{crop['crop_of']}/")
        crops = original[original.index('<ul class="crops">') :]
        assert '<img src="/' in crops.split("</ul>", 1)[0]
    # I3 is in the crop and in the original: his page shows the original once
    ivan = page(site, "/family/en/person/I3/")
    assert ivan.count(f'href="/family/en/photo/{crop["crop_of"]}/"') >= 1


def test_new_photo_and_document_are_marked_in_the_family_area_only(tmp_path):
    site = built(tmp_path)
    mark = '<span class="tag tag-new">new</span>'
    assert page(site, "/family/en/photos/").count(mark) == 1  # the portrait
    assert page(site, "/family/en/documents/").count(mark) == 1  # D1
    assert mark not in page(site, "/en/photos/") and mark not in page(site, "/en/documents/")


def test_person_only_in_a_crop_finds_the_original_on_their_page(tmp_path):
    def in_crop_only(data, files):
        crop = next(m for m in data["media.json"] if "crop_of" in m)
        crop["depicted"].append({"person_id": "I2", "visibility": "public"})

    site = built(tmp_path, in_crop_only)
    media = json.loads((tmp_path / "bundle" / "media.json").read_text(encoding="utf-8"))
    original = next(m for m in media if "crop_of" in m)["crop_of"]
    for url in ("/en/person/I2/", "/family/en/person/I2/"):
        assert f'/photo/{original}/"' in page(site, url), url


def test_search_finds_a_feminine_surname_by_its_base_form(tmp_path):
    site = built(tmp_path)
    index = json.loads((site / "en" / "search" / "index.json").read_text(encoding="utf-8"))
    anna = next(e for e in index if e["u"] == "/en/person/I2/")
    assert "vereskov" in anna["k"].split()  # her names say only Vereskova


def big_fold(data, files):
    """Three more invented uncles of I1, each with four children: the father's fold then
    holds 17 people, above the flat limit."""
    extended(data, files)
    uncles = []
    for u in range(3):
        uncle, kids = f"U{u}", [f"U{u}C{c}" for c in range(4)]
        uncles.append(uncle)
        for pid in (uncle, *kids):
            data["persons.json"].append(
                {
                    "id": pid,
                    "names": [{"lang": "ru", "type": "birth", "given": pid, "surname": "Вересков"}],
                    "sex": "male",
                    "visibility": "family",
                }
            )
        data["families.json"].append(
            {"id": f"UF{u}", "partners": [uncle], "children": kids, "visibility": "family"}
        )
    grandfather = next(f for f in data["families.json"] if f["partners"] == ["K5"])
    grandfather["children"] += uncles
    data["manifest.json"]["counts"]["persons"] += 15
    data["manifest.json"]["counts"]["families"] += 3


def test_a_large_fold_is_split_by_brother_or_sister(tmp_path):
    from kinship.reader import FOLD_FLAT

    html = page(built(tmp_path, big_fold), "/family/person/I1/")
    tree = html[html.index('id="tree"') : html.index('id="panel"')]
    fold = tree[tree.index('<details class="side"><summary>отец') :]
    fold = fold[: fold.index("</details></div></details>") + len("</details></div></details>")]
    assert fold.startswith('<details class="side"><summary>отец: братья, сёстры и их семьи: 17')
    assert 17 > FOLD_FLAT
    groups = re.findall(r'<details class="side sub"><summary>([^<]*)', fold)
    assert groups == [
        "дядя, Кузьма Вересков: 2",
        "дядя, U0 Вересков: 5",
        "дядя, U1 Вересков: 5",
        "дядя, U2 Вересков: 5",
    ]
    ids = re.findall(r'data-id="([^"]+)"', fold)
    assert len(ids) == len(set(ids)) == 17  # everyone once
    # small folds stay flat; the printable report keeps the line flat too
    assert '<details class="side sub">' not in page(
        built(tmp_path / "s", extended), "/family/person/I1/"
    )
    assert '<details class="side sub">' not in page(
        built(tmp_path / "r", big_fold), "/family/person/I1/report/"
    )


def test_a_large_family_inside_a_fold_is_split_again_by_children(tmp_path):
    def huge_uncle(data, files):
        big_fold(data, files)
        # U0's four sons each get three invented children: U0's family is 17 people
        for c in range(4):
            son, kids = f"U0C{c}", [f"U0C{c}G{g}" for g in range(3)]
            for pid in kids:
                data["persons.json"].append(
                    {
                        "id": pid,
                        "names": [
                            {"lang": "ru", "type": "birth", "given": pid, "surname": "Вересков"}
                        ],
                        "sex": "female",
                        "visibility": "family",
                    }
                )
            data["families.json"].append(
                {"id": f"G{c}", "partners": [son], "children": kids, "visibility": "family"}
            )
        data["manifest.json"]["counts"]["persons"] += 12
        data["manifest.json"]["counts"]["families"] += 4

    html = page(built(tmp_path, huge_uncle), "/family/person/I1/")
    tree = html[html.index('id="tree"') : html.index('id="panel"')]
    fold = tree[tree.index('<details class="side"><summary>отец') :]
    summaries = re.findall(r'<details class="side sub"><summary>([^<]*)', fold)
    assert "дядя, U0 Вересков: 17" in summaries
    # inside it: U0 on his own, then one group per son with his three children
    assert summaries[summaries.index("дядя, U0 Вересков: 17") + 1] == (
        "двоюродный брат, U0C0 Вересков: 4"
    )
    ids = re.findall(r'data-id="([^"]+)"', fold.split("</section>", 1)[0])  # this fold only
    assert len(ids) == len(set(ids)) == 29  # K6, K7, three uncles' families: 2 + 17 + 5 + 5


# --- A calmer person page (ADR-034) -------------------------------------------------------


def test_relatives_claims_are_not_listed_on_the_page_only_in_the_panel(tmp_path):
    html = page(built(tmp_path, cousin_in_question), "/family/person/I1/")
    main = html[html.index("<main") :]
    store = main[main.index('<div class="details-store" hidden>') :]
    store = store[: store.index("<script>")]
    assert 'id="details"' not in main  # no visible list of every marked relative
    assert '<section class="detail" id="p-K7">' in store  # the cousin's claims, for the panel
    assert "Утверждение C7." not in main.replace(store, "")  # nowhere else on the page


def test_a_long_claim_shows_its_start_and_the_rest_on_request(tmp_path):
    long_text = " ".join(["Слово"] * 120) + " конец."

    def long_claim(data, files):
        data["evidence.json"][0]["text"] = {"ru": long_text, "en": long_text}

    site = built(tmp_path, long_claim)
    person = page(site, "/family/person/I1/")
    claims = person[person.index('<h2 id="overview">') :]
    assert '<details class="more"><summary><span class="excerpt">Слово' in claims
    assert "…</span>" in claims and "конец." in claims  # the full text on request
    report = page(site, "/family/person/I1/report/")
    assert '<details class="more">' not in report and "конец." in report  # the report is full
    short = page(built(tmp_path / "s"), "/family/person/I1/")
    assert '<details class="more">' not in short  # short claims are shown whole


def test_only_marked_cards_carry_an_info_link_to_their_claims(tmp_path):
    """ADR-035: the card always opens the person's page; the info link beside a marked card
    opens the panel, and without the script leads to that person's claims."""
    site = built(tmp_path, cousin_in_question)
    html = page(site, "/family/person/I1/")
    tree = html[html.index('id="tree"') : html.index('id="panel"')]
    peeks = re.findall(r'<a class="peek" href="([^"]+)" data-for="([^"]+)"', tree)
    marked = re.findall(r'data-id="([^"]+)" data-marks="\w', tree)
    assert peeks and sorted(pid for _, pid in peeks) == sorted(marked)
    assert all(href == f"/family/person/{pid}/#overview" for href, pid in peeks)
    assert re.search(
        r'<aside class="panel" id="panel" aria-live="polite"[^>]*><div class="rest">', html
    )
    report = page(site, "/family/person/I1/report/")
    assert 'class="peek"' not in report  # print has no links


def test_other_facts_counts_the_rows_it_folds_alike_in_both_languages(tmp_path):
    """The count is of rows, not of names and occupations: a person with more spellings in
    one language showed different numbers on the two pages (external audit, 2026-11-17)."""

    def spellings(data, files):
        person = next(p for p in data["persons.json"] if p["id"] == "I1")
        person["names"] += [
            {"lang": "ru", "type": "variant", "given": "Петр", "surname": "Вересков"},
            {"lang": "ru", "type": "variant", "given": "Пётр", "surname": "Верёсков"},
            {"lang": "en", "type": "variant", "given": "Petr", "surname": "Vereskov"},
        ]
        person["occupations"] = [
            {"ru": "мельник", "en": "miller"},
            {"ru": "купец", "en": "merchant"},
        ]

    site = built(tmp_path, spellings)
    counts = []
    for url in ("/family/person/I1/", "/family/en/person/I1/"):
        html = page(site, url)
        more = html[html.index('<details class="more-facts">') :]
        more = more[: more.index("</details>")]
        count = int(re.search(r"<summary>[^<]+: (\d+)</summary>", more).group(1))
        assert count == more.count("<dt>"), url
        counts.append(count)
    assert counts[0] == counts[1]


def test_the_top_of_a_family_page_holds_birth_and_death_and_folds_the_rest(tmp_path):
    """ADR-035: the same two rows for everyone, a dash when unknown; other facts, marriages
    with the partner's name among them, folded under one line."""
    site = built(tmp_path)
    html = page(site, "/family/en/person/I1/")
    head = html[html.index('<div class="head">') : html.index('<h2 id="diagram">')]
    assert re.findall(r"<dt>([^<]+)</dt>", head.split("<details")[0]) == ["Birth", "Death"]
    more = head[head.index('<details class="more-facts">') :]
    assert re.search(r"<summary>Other facts: \d+</summary>", more)
    assert re.search(r'<dt>Marriage \(<a href="/family/en/person/I2/">', more)

    def undated(data, files):
        next(p for p in data["persons.json"] if p["id"] == "I3").pop("events", None)

    unknown = page(built(tmp_path / "u", undated), "/family/en/person/I3/")
    head = unknown[unknown.index('<div class="head">') : unknown.index('<h2 id="diagram">')]
    assert head.count("<dd>—</dd>") == 2
    assert '<dd title="about 1880">about 1880</dd>' in page(site, "/family/en/person/I3/")
    assert '<p class="sub">' not in html  # years and occupations are in the rows


def test_a_family_person_page_lists_documents_and_photos_as_rows(tmp_path):
    """A thumbnail with the title beside it, as many columns as fit, so a few items with
    long titles do not leave a tall narrow column. Public person pages do the same
    (ADR-048); index pages keep the grid."""
    site = built(tmp_path)
    family = page(site, "/family/person/I1/")
    assert family.count('<ul class="cards rows">') == 2  # documents and photos
    assert page(site, "/person/I1/").count('<ul class="cards rows">') == 2
    assert '<ul class="cards rows">' not in page(site, "/family/documents/")


def test_a_marked_persons_panel_shows_their_facts_and_records(tmp_path):
    """Every marked person's details open with birth, death and how many records of this
    part name them, linked to their page's list, before their claims; the records
    themselves are not listed (maintainer, 2026-11-17); with no records, no Records line."""
    site = built(tmp_path)
    for prefix in ("", "/family"):
        html = page(site, f"{prefix}/en/person/I1/")
        start = html.index('<section class="detail" id="p-I1">')
        detail = html[start : html.index("</section>", start)]
        assert '<p class="small">Birth: 2 March 1850' in detail
        assert '<p class="small">Death: 1921' in detail
        records = re.search(r'<p class="small"><a href="([^"]*)">Records: (\d+)</a></p>', detail)
        assert records[1] == f"{prefix}/en/person/I1/#documents"
        assert 'id="documents"' in html
        page_docs = html.split('id="documents"')[1].split("<h2")[0]
        page_photos = html.split('id="photos"')[1].split("<h2")[0]
        assert int(records[2]) == page_docs.count("<li") + page_photos.count("<li") >= 2
        head = detail[: detail.index("<h4>")]  # claims below may cite documents
        assert "/document/" not in head and "/photo/" not in head  # no list in the panel
        assert detail.index("Records: ") < detail.index("<h4>")  # before his claims
    html = page(site, "/family/en/person/I6/")  # marked for disagreeing records only
    start = html.index('<section class="detail" id="p-I6">')
    assert "Records: " not in html[start : html.index("</section>", start)]


def test_no_narrative_appears_on_a_person_page(tmp_path):
    """ADR-071: narratives are not shown on person pages; the overview shows the person's bio."""
    site = built(tmp_path)
    # I3 is named by N2 but N2 must not appear on their page
    son = page(site, "/family/person/I3/")
    assert re.findall(r'id="finding-(N\d)"', son) == []
    assert "Семья переехала." not in son
    # I1 has claim C1; I6 has conflicting events: both get an overview section
    assert '<h2 id="overview">' in page(site, "/family/person/I1/")
    assert '<h2 id="overview">' in page(site, "/family/person/I6/")
    # I2, I5 have no claims and no disputed events: no overview section
    for pid in ("I2", "I5"):
        assert '<h2 id="overview">' not in page(site, f"/family/person/{pid}/"), pid


def many_facts(data, files):
    days = ["2026-10-01", "2026-11-04", "2026-10-20", "2026-11-09", "2026-09-15"]
    for n, day in enumerate(days, start=1):
        data["evidence.json"].append(
            {
                "id": f"F{n}",
                "text": {"ru": f"Факт F{n}.", "en": f"Fact F{n}."},
                "persons": ["I1"],
                "status": "unresolved" if n == 5 else "corroborated",  # F5: an old doubt
                "documents": [],
                "found_on": day,
                "visibility": "family",
            }
        )
    data["manifest.json"]["counts"]["claims"] += len(days)


IN_QUESTION = (
    r'<h(\d) class="in-question"><span class="tag tag-questioned">([^<]+)</span> (\d+)</h\1>'
)


def test_the_panel_shows_every_doubt_then_the_newest_facts(tmp_path):
    """ADR-059: F5, an old doubt, under the card's own "in question" words; then ADR-058's
    three most recently found other facts, newest first: F4 (9 November), F2 (4 November)
    and the fixture's C1 (3 November); not F3 or F1."""
    html = page(built(tmp_path, many_facts), "/family/person/I1/")
    me = detail(html, "I1")
    doubts, recent = me.split("<h4>Последние находки</h4>")
    assert re.search(IN_QUESTION, doubts).groups() == ("4", "под вопросом", "1")
    assert re.findall(r"Факт (F\d)\.", doubts) == ["F5"]
    assert re.findall(r"Факт (F\d)\.", recent) == ["F4", "F2"]
    assert recent.index("Факт F2.") < recent.index("Пётр родился в 1850 году.")
    assert 'href="/family/person/I1/#overview">Все факты: ' in me
    bottom = html[html.index('<h2 id="overview">') :]
    assert all(f"Факт F{n}." in bottom for n in range(1, 6))  # the full biography


def test_what_puts_a_person_in_question_is_listed_under_those_words(tmp_path):
    """ADR-059: a card marked "in question" has a matching block in the panel and at the
    head of the page's claims, listing exactly its causes: here I6's death, whose records
    disagree, with no claims about her; a doubtful claim is listed in the block only."""
    site = built(tmp_path, many_facts)
    assert "in-question" not in page(site, "/en/person/I6/")  # public: one version, unmarked
    html = page(site, "/family/en/person/I6/")
    assert re.search(r'class="node[^"]* is-questioned[^"]*"[^>]* data-id="I6"', html)
    me = detail(html, "I6")
    assert re.search(IN_QUESTION, me).groups() == ("4", "in question", "1")
    assert "<li>Death: 1960; 1963 · the records disagree</li>" in me
    assert "Nothing found yet" not in me
    claims = html[html.index('<h2 id="overview">') :]
    assert re.search(IN_QUESTION, claims).groups() == ("3", "in question", "1")
    claims = page(site, "/family/person/I1/").split('<h2 id="overview">')[1]
    block, rest = claims.split("</ul>", 1)
    assert "Факт F5." in block and "Факт F5." not in rest  # once, in the block
    assert all(f"Факт F{n}." in rest for n in range(1, 5))
    for pid in ("I2", "I3"):  # nothing puts them in question: no block of their own
        html = page(site, f"/family/en/person/{pid}/")
        claims = html.split('<h2 id="overview">')[1] if '<h2 id="overview">' in html else ""
        assert "in-question" not in detail(html, pid) + claims, pid
