"""Copy the public sample build into a Pages artifact and apply its URL prefix."""

import json
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT_URL = re.compile(r'(?P<attribute>\s(?:href|src|action|data-index)=")(?P<url>/(?!/)[^"]*)')


def stage_demo(site: Path, artifact: Path, base_path: str) -> None:
    if base_path and not re.fullmatch(r"/[\w.-]+(?:/[\w.-]+)*", base_path):
        raise ValueError("Expected a Pages URL prefix such as /kinship-site")
    shutil.copytree(site, artifact, ignore=shutil.ignore_patterns("family"))

    def rebase(url: str) -> str:
        if not url.startswith("/") or url.startswith("//"):
            raise ValueError(f"Expected a site URL: {url}")
        path = urlsplit(url).path
        relative = Path(path.lstrip("/"))
        if ".." in relative.parts or relative.parts[:1] == ("family",):
            raise ValueError(f"Unexpected public URL: {url}")
        if path.endswith("/"):
            relative /= "index.html"
        if not (artifact / relative).is_file():
            raise ValueError(f"URL has no file in the Pages artifact: {url}")
        return base_path + url

    for page in artifact.rglob("*.html"):
        html = page.read_text(encoding="utf-8")
        html = ROOT_URL.sub(
            lambda match: match["attribute"] + rebase(match["url"]),
            html,
        )
        page.write_text(html, encoding="utf-8")
    for index in artifact.glob("**/search/index.json"):  # one per language
        entries = json.loads(index.read_text(encoding="utf-8"))
        for entry in entries:
            entry["u"] = rebase(entry["u"])
        index.write_text(json.dumps(entries, ensure_ascii=False) + "\n", encoding="utf-8")
    for tree in artifact.glob("**/tree/data.json"):  # one per language
        data = json.loads(tree.read_text(encoding="utf-8"))
        for person in data["people"]:
            for key in ("u", "i"):  # their page and portrait; a placeholder has neither
                if key in person:
                    person[key] = rebase(person[key])
        tree.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    site_dir, artifact_dir, pages_base = sys.argv[1:]
    stage_demo(Path(site_dir), Path(artifact_dir), pages_base)
