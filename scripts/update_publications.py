"""Refresh the studies listed on the homepage, keeping the curated media links."""
import argparse
import html
import json
import re
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
SCHOLAR = "https://scholar.google.com/citations?user=EHnCIIwAAAAJ&hl=en"
SCHOLAR_WORKS = SCHOLAR + "&pagesize=100"
ARXIV = "https://export.arxiv.org/api/query?" + urlencode({
    "search_query": "au:Sergeyuk", "start": 0, "max_results": 100,
    "sortBy": "submittedDate", "sortOrder": "descending",
})
OPENALEX = "https://api.openalex.org/works?" + urlencode({
    "filter": "author.id:A5048973290", "per_page": 100,
    "select": "display_name,doi,publication_year,primary_location,type,authorships",
})
KAIROS = "https://kairos.jetbrains.com/sitemap.xml"
JETBRAINS = "https://blog.jetbrains.com/author/agnia-sergeyuk/"
START = "<!-- publications:start -->"
END = "<!-- publications:end -->"
VISIBLE_CITATION_THRESHOLD = 10
AUTHOR_SOURCE_PRIORITY = {"indexed_preprint": 1, "arxiv": 2, "published": 3, "manual": 4}


def clean(value):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value)).split())


def title_key(title):
    key = "".join(char for char in unicodedata.normalize("NFKC", title).casefold() if char.isalnum())
    if key == "understandingpromptprogrammingtasksandquestions":
        return "understandingdeveloperinformationneedsforsoftwarewithembeddednaturallanguageprompts"
    return key


def abbreviate_author(name):
    if "," in name:
        family, given = (part.strip() for part in name.split(",", 1))
    else:
        given, _, family = name.rpartition(" ")
    initials = " ".join(f"{part[0]}." for part in re.findall(r"[^\W\d_]+", given))
    return f"{initials} {family}" if initials else family


def url_key(url):
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    if parts.hostname == "doi.org":
        return path.casefold()
    if parts.hostname in {"arxiv.org", "export.arxiv.org"}:
        preprint = re.fullmatch(r"/(?:abs|pdf)/(\d{4}\.\d+)(?:v\d+)?(?:\.pdf)?", path)
        if preprint:
            return f"arxiv:{preprint[1]}"
    return parts._replace(path=path, fragment="").geturl()


def keep_study(study, excluded_titles, excluded_ids):
    return title_key(study["title"]) not in excluded_titles and not any(
        url_key(study[key]) in excluded_ids for key in ("paper", "arxiv", "openreview", "scholar") if key in study
    )


def snapshot_studies(studies):
    # The catalogue is the source of truth for links and author lists added by hand.
    records = []
    for study in studies:
        record = {key: value for key, value in study.items() if key not in {"writeups", "videos", "openreview"}}
        writeups = [
            item for item in study.get("writeups", [])
            if item.get("matched_title") and title_key(item["matched_title"]) == title_key(study["title"])
        ]
        if writeups:
            record["writeups"] = writeups
        if record.get("authors_source") == "manual":
            record.pop("authors", None)
            record.pop("authors_source")
        records.append(record)
    return records


def fetch(url):
    request = Request(url, headers={"User-Agent": "HugniaPortfolio/1.0 (+https://github.com/hugnia)"})
    with urlopen(request, timeout=15) as response:
        return response.read().decode(response.headers.get_content_charset() or "utf-8")


def parse_scholar(page):
    studies = []
    for row in re.findall(r'<tr\b[^>]*class="gsc_a_tr"[^>]*>(.*?)</tr>', page, re.S):
        title = re.search(r'<a\b[^>]*class="gsc_a_at"[^>]*>(.*?)</a>', row, re.S)
        year = re.search(r'<span class="gsc_a_h gsc_a_hc gs_ibl">(\d{4})</span>', row)
        if not title or not year:
            continue
        href = re.search(r'href="([^"]+)"', title[0])
        if href:
            url = urljoin(SCHOLAR, html.unescape(href[1]))
            if urlsplit(url).hostname == "scholar.google.com":
                study = {"title": clean(title[1]), "year": int(year[1]), "scholar": url}
                cited_by = re.search(r'<a\b[^>]*class="gsc_a_ac[^"]*"[^>]*>(.*?)</a>', row, re.S)
                if cited_by:
                    count = clean(cited_by[1]).replace(",", "")
                    if not count or count.isdecimal():
                        study["citations"] = int(count or "0")
                studies.append(study)
    return studies


def parse_arxiv(feed):
    studies = []
    for entry in ElementTree.fromstring(feed).findall("{*}entry"):
        authors = [clean(author.findtext("{*}name", "")) for author in entry.findall("{*}author")]
        if not any(title_key(author) == "agniasergeyuk" for author in authors):
            continue
        identifier = re.search(r"/abs/(\d{4}\.\d+)", entry.findtext("{*}id", ""))
        if identifier:
            studies.append({
                "title": clean(entry.findtext("{*}title", "")),
                "year": int(entry.findtext("{*}published")[:4]),
                "arxiv": f"https://arxiv.org/abs/{identifier[1]}",
                "authors": [author for author in authors if author],
                "authors_source": "arxiv",
            })
    return studies


def parse_openalex(payload):
    studies = []
    for work in json.loads(payload)["results"]:
        doi = work["doi"]
        if work["type"] in {"dataset", "erratum", "paratext"} or not doi:
            continue
        record = {"title": clean(work["display_name"]), "year": work["publication_year"]}
        preprint = re.fullmatch(r"https://doi\.org/10\.48550/arxiv\.(\d{4}\.\d+)", doi, re.I)
        if preprint:
            record["arxiv"] = f"https://arxiv.org/abs/{preprint[1]}"
        elif doi.startswith("https://doi.org/10."):
            record["paper"] = doi
            location = work.get("primary_location") or {}
            venue = (location.get("source") or {}).get("display_name")
            if venue:
                record["venue"] = venue
        else:
            continue
        authors = [
            clean(authorship.get("raw_author_name") or (authorship.get("author") or {}).get("display_name") or "")
            for authorship in work.get("authorships", [])
        ]
        if authors and all(authors):
            record["authors"] = authors
            record["authors_source"] = "indexed_preprint" if preprint else "published"
        studies.append(record)
    return studies


def merge_studies(*sources):
    studies = []
    for source in sources:
        for incoming in source:
            identifiers = {(key, url_key(incoming[key])) for key in ("paper", "arxiv") if key in incoming}
            match = next(
                (study for study in studies if title_key(study["title"]) == title_key(incoming["title"])
                 or any(key in study and url_key(study[key]) == value for key, value in identifiers)),
                None,
            )
            if match is None:
                studies.append(dict(incoming))
                continue
            if "paper" in incoming and "paper" not in match:
                match.update({key: incoming[key] for key in ("title", "year")})
            if incoming.get("authors") and (
                not match.get("authors")
                or AUTHOR_SOURCE_PRIORITY.get(incoming.get("authors_source"), 0)
                >= AUTHOR_SOURCE_PRIORITY.get(match.get("authors_source"), 0)
            ):
                match["authors"] = incoming["authors"]
                match["authors_source"] = incoming.get("authors_source")
            for key, value in incoming.items():
                if key in {"writeups", "videos"}:
                    links = match.get(key, [])
                    known_urls = {url_key(item["url"]) for item in links}
                    match[key] = links + [item for item in value if url_key(item["url"]) not in known_urls]
                elif key == "citations":
                    match[key] = value
                elif key not in {"authors", "authors_source"}:
                    match.setdefault(key, value)
    return sorted(studies, key=lambda study: (
        -study.get("citations", -1), -study["year"], title_key(study["title"])
    ))


def read_article(url):
    try:
        page = fetch(url)
    except (OSError, ValueError) as error:
        print(f"Could not read {url}: {error}", file=sys.stderr)
        return url, ""
    match = re.search(r"<title\b[^>]*>(.*?)</title>", page, re.I | re.S)
    title = clean(match[1]) if match else ""
    title = re.split(r"\s+(?:—|–|-)\s+(?:JetBrains Research|The JetBrains Blog)", title)[0]
    return url, title


def add_matching_writeups(studies, sitemap, archive, excluded_links):
    urls = {
        node.text for node in ElementTree.fromstring(sitemap).findall(".//{*}loc")
        if node.text and node.text.startswith("https://kairos.jetbrains.com/research/articles/")
    }
    urls.update(re.findall(r'href="(https://blog\.jetbrains\.com/research/20\d{2}/\d{2}/[a-z0-9-]+/)"', archive))
    existing = {url_key(link["url"]) for study in studies for link in study.get("writeups", [])}
    blocked_urls = existing | excluded_links
    urls = {url for url in urls if url_key(url) not in blocked_urls}
    by_title = {title_key(study["title"]): study for study in studies}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for url, title in pool.map(read_article, sorted(urls)):
            study = by_title.get(title_key(title))
            if title and study:
                label = "Kairos write-up" if urlsplit(url).hostname == "kairos.jetbrains.com" else "JetBrains write-up"
                study.setdefault("writeups", []).append({"label": label, "url": url, "matched_title": title})


def link(label, url, title):
    if urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise ValueError(f"Expected an HTTPS publication link: {url}")
    name = html.escape(f"{label} for {title}", quote=True)
    return f'<a href="{html.escape(url, quote=True)}" aria-label="{name}">{html.escape(label)} <span aria-hidden="true">↗</span></a>'


def render_list(studies, excluded_links, indent):
    rows = [f'{indent}<ul class="study-list">']
    for study in studies:
        title = study["title"]
        venue = study.get("venue") or ("Preprint" if study.get("arxiv") or study.get("openreview") else "")
        metadata = f'{study["year"]} · {venue}' if venue else str(study["year"])
        count = study.get("citations", 0)
        if count >= VISIBLE_CITATION_THRESHOLD:
            metadata += f" · {count:,} citations"
        links = []
        if study.get("paper") and url_key(study["paper"]) not in excluded_links:
            links.append(link(study.get("paper_label", "Paper"), study["paper"], title))
        if study.get("arxiv") and url_key(study["arxiv"]) not in excluded_links:
            links.append(link("arXiv", study["arxiv"], title))
        if study.get("openreview") and url_key(study["openreview"]) not in excluded_links:
            links.append(link("OpenReview", study["openreview"], title))
        if not links and study.get("scholar") and url_key(study["scholar"]) not in excluded_links:
            links.append(link("Google Scholar", study["scholar"], title))
        for kind in ("writeups", "videos"):
            links.extend(
                link(item["label"], item["url"], title)
                for item in study.get(kind, []) if url_key(item["url"]) not in excluded_links
            )
        rows.extend([
            f'{indent}  <li class="study" data-year="{study["year"]}">',
            f'{indent}    <p class="label">{html.escape(metadata)}</p>',
            f'{indent}    <h3>{html.escape(title)}</h3>',
        ])
        authors = [html.escape(abbreviate_author(name)) for name in study.get("authors", [])]
        if authors:
            author_line = ", ".join(
                f"<strong>{name}</strong>" if name == "A. Sergeyuk" else name for name in authors
            )
            rows.append(f'{indent}    <p class="paper-authors">{author_line}</p>')
        if links:
            rows.append(f'{indent}    <div class="study-links">{"".join(links)}</div>')
        rows.append(f'{indent}  </li>')
    rows.append(f"{indent}</ul>")
    return "\n".join(rows)


def render(studies, excluded_links):
    ranked = [study for study in studies if study.get("citations", -1) >= VISIBLE_CITATION_THRESHOLD]
    more = [study for study in studies if 0 <= study.get("citations", -1) < VISIBLE_CITATION_THRESHOLD]
    uncounted = [study for study in studies if "citations" not in study]
    sections = []
    if ranked:
        sections.append(render_list(ranked, excluded_links, "          "))
    if more:
        sections.append(
            '          <details id="more-publications">\n'
            f'            <summary>More papers ({len(more)})</summary>\n'
            f'{render_list(more, excluded_links, "            ")}\n'
            '          </details>'
        )
    if uncounted:
        sections.append(render_list(uncounted, excluded_links, "          "))
    return "\n".join(sections)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Render the checked-in catalogue only.")
    parser.add_argument("--snapshot", type=Path, help="Keep studies discovered on previous runs.")
    args = parser.parse_args()
    baseline = json.loads((ROOT / "data" / "publications.json").read_text())
    exclusions = json.loads((ROOT / "data" / "publication_exclusions.json").read_text())
    excluded_titles = {title_key(value) for value in exclusions["studies"] if not value.startswith("https://")}
    excluded_ids = {url_key(value) for value in exclusions["studies"] if value.startswith("https://")}
    excluded_links = {url_key(value) for value in exclusions["links"]}
    sources = [baseline]
    if args.snapshot and args.snapshot.is_file():
        sources.append(snapshot_studies(json.loads(args.snapshot.read_text())))
    if not args.offline:
        for name, url, parse in (
            ("arXiv", ARXIV, parse_arxiv), ("OpenAlex", OPENALEX, parse_openalex),
            ("Google Scholar", SCHOLAR_WORKS, parse_scholar),
        ):
            try:
                records = parse(fetch(url))
                if not records:
                    raise ValueError("no usable publications returned")
                sources.append(records)
                print(f"{name}: {len(records)} records")
            except (OSError, ValueError, KeyError, ElementTree.ParseError) as error:
                if name != "Google Scholar":
                    raise RuntimeError(f"{name} refresh failed: {error}") from error
                print(f"Google Scholar refresh skipped: {error}", file=sys.stderr)
    studies = [
        study for study in merge_studies(*sources) if keep_study(study, excluded_titles, excluded_ids)
    ]
    if not args.offline:
        try:
            add_matching_writeups(studies, fetch(KAIROS), fetch(JETBRAINS), excluded_links)
        except (OSError, ValueError, ElementTree.ParseError) as error:
            print(f"Write-up discovery skipped: {error}", file=sys.stderr)

    index = ROOT / "index.html"
    page = index.read_text()
    before, start, rest = page.partition(START)
    _, end, after = rest.partition(END)
    if not start or not end:
        raise ValueError("Could not locate the publication list in index.html")
    index.write_text(f"{before}{START}\n{render(studies, excluded_links)}\n          {END}{after}")
    if args.snapshot and not args.offline:
        args.snapshot.write_text(json.dumps(snapshot_studies(studies), ensure_ascii=False, indent=2) + "\n")
    print(f"Rendered {len(studies)} publications")


if __name__ == "__main__":
    main()
