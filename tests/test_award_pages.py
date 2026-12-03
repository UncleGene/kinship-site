"""Award facts on pages (ADR-067 layout and note addenda, R-23): a row with a small image
among the other facts, an award page with the full image, credit and holders, a credits
page, and small images in the panel."""

from __future__ import annotations

from pages import built, page
from synthetic import add_award


def awards(data, files):
    add_award(data, files, note={"ru": "Указ № 7", "en": "Decree No 7"})
    add_award(data, files, award="A2", name=("Медаль Без", "Medal Without"), rgb=None)


def test_a_person_page_shows_each_award_as_a_row_linking_to_its_page(tmp_path):
    html = page(built(tmp_path, awards), "/en/person/I1/")
    row = html[html.index('class="award-row"') :]
    assert '<a href="/en/award/A1/">Order of Testing</a>' in row
    assert 'class="award-icon"' in row.split("</dd>")[0]  # its emblem
    assert "Decree No 7" in row.split("</dd>")[0]  # the fact's own note
    second = row.split("</dd>")[1]
    assert '<a href="/en/award/A2/">Medal Without</a>' in second
    assert "award-mark" in second  # no image: the neutral mark


def test_the_panel_shows_the_persons_awards_as_small_images(tmp_path):
    html = page(built(tmp_path, awards), "/en/person/I1/")
    panel = html[html.index('id="p-I1"') :].split("</section>")[0]
    assert panel.count('href="/en/award/') == 2
    assert 'title="Order of Testing"' in panel


def test_an_award_page_shows_the_full_image_its_credit_and_holders(tmp_path):
    site = built(tmp_path, awards)
    html = page(site, "/en/award/A1/")
    assert "<h1>Order of Testing</h1>" in html
    assert 'alt="Order of Testing"' in html
    assert 'href="https://example.org/emblem"' in html and "Synthetic fixture" in html
    assert 'href="/en/person/I1/"' in html
    assert "Медаль" not in page(site, "/en/award/A1/")


def test_the_credits_page_lists_each_award_with_its_credit(tmp_path):
    html = page(built(tmp_path, awards), "/en/awards/")
    assert html.count('href="/en/award/') == 2
    assert html.count("Synthetic fixture") == 1  # only the award with an image


def test_credit_text_is_escaped(tmp_path):
    def mutate(data, files):
        add_award(data, files)
        data["media.json"][-1]["credit"]["attribution"] = '<b>x</b> & "y"'

    html = page(built(tmp_path, mutate), "/en/award/A1/")
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt; &amp;" in html
