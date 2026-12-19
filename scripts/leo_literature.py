"""Rebuild a title-level LEO PNT candidate index. Never treat a hit as validation."""
import argparse
import csv
import html
import json
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CUTOFF = "2026-12-19"
TERMS = (
    "LEO PNT",
    "low Earth orbit positioning navigation timing",
    "Starlink Doppler positioning",
    "Starlink timing navigation pseudorange",
    "low earth orbit signals of opportunity navigation",
    "LEO Doppler navigation",
    "LEO satellite Doppler positioning",
    "LEO satellite INS navigation",
    "Doppler satellite navigation Transit",
    "LEO satellite TDOA FDOA positioning",
    "Iridium signals opportunity positioning",
    "OneWeb satellite navigation positioning",
    "Orbcomm satellite navigation positioning",
    "LEO enhanced GNSS precise point positioning",
    "LEO augmentation PPP RTK CENTISPACE",
    "LEO satellite orbit clock navigation ephemeris",
    "LEO PNT time synchronization",
    "LEO PNT integrity positioning",
    "LEO satellite navigation 5G NTN positioning",
    "LEO inter satellite autonomous navigation clock",
    "LEO PNT ambiguity resolution carrier phase",
    "LEO STAN simultaneous tracking navigation",
    "LEO high dynamics Doppler acquisition positioning",
    "LEO PNT starlink differential positioning",
    "低轨卫星 多普勒 定位",
    "低轨卫星 增强 导航 精密单点定位",
    "低轨卫星机会信号导航定位",
    "低轨卫星 星历 钟差 导航",
    "LEO PNT Xona Celeste dedicated satellite navigation",
    "LEO satellites positioning Doppler time navigation",
)
CROSSREF = {0, 2, 3, 4, 5, 7, 10, 11, 13, 14, 15, 16, 17, 18, 20, 22, 23, 24, 25, 26, 27}
ARXIV = (
    'ti:"Starlink" AND (abs:positioning OR abs:timing OR abs:localization OR abs:navigation OR abs:doppler)',
    '(ti:LEO OR ti:"Low Earth Orbit") AND (ti:navigation OR ti:positioning OR ti:PNT OR ti:localization OR ti:timing)',
    'ti:"NTN" AND (ti:positioning OR ti:localization OR ti:timing)',
    '(ti:Iridium OR ti:Orbcomm OR ti:OneWeb) AND (abs:doppler OR abs:positioning OR abs:navigation)',
)


def searches():
    for i, term in enumerate(TERMS):
        yield f"oa{i:02}.json", "https://api.openalex.org/works", {
            "search": term, "filter": f"to_publication_date:{CUTOFF}", "per_page": 100,
            "select": "id,doi,title,publication_date,language,primary_location,"
                      "open_access,abstract_inverted_index,cited_by_count,is_retracted",
        }
    for i in sorted(CROSSREF):
        yield f"cr{i:02}.json", "https://api.crossref.org/works", {
            "query.title": TERMS[i], "filter": f"until-pub-date:{CUTOFF}",
            "rows": 100, "select": "DOI,title,published,abstract,URL,link",
        }
    for i, query in enumerate(ARXIV):
        yield f"ax{i}.xml", "https://export.arxiv.org/api/query", {
            "search_query": query, "max_results": 150,
            "sortBy": "submittedDate", "sortOrder": "descending",
        }


def fetch(path, url, params):
    request = Request(url + "?" + urlencode(params),
                      headers={"User-Agent": "LeoSOP-literature-review/0.1"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=60) as response:
                data = response.read()
            list(parse(path.name, data))  # reject malformed responses before caching
            path.write_bytes(data)
            return
        except (OSError, ValueError, ET.ParseError):
            if attempt == 2:
                raise
            time.sleep(10 * (attempt + 1))


def openalex_abstract(item):
    words = item.get("abstract_inverted_index") or {}
    return " ".join(word for _, word in sorted(
        (position, word) for word, positions in words.items() for position in positions))


def parse(name, data):
    if name.startswith("oa"):
        for item in json.loads(data)["results"]:
            yield (item["title"], item["publication_date"], item["doi"], item["id"],
                   openalex_abstract(item), item["is_retracted"])
    elif name.startswith("cr"):
        for item in json.loads(data)["message"]["items"]:
            parts = item.get("published", {}).get("date-parts", [[]])[0]
            date = "-".join(f"{x:02}" for x in parts if x)
            yield ((item.get("title") or [""])[0], date, item["DOI"], item["URL"],
                   item.get("abstract"), False)
    else:
        for item in ET.fromstring(data).findall("{*}entry"):
            link = item.findtext("{*}id").replace("http://", "https://", 1)
            if "/abs/" not in link:
                raise ValueError(f"Unexpected arXiv result: {link}")
            yield (item.findtext("{*}title"), item.findtext("{*}published")[:10],
                   item.findtext("{*}doi"), re.sub(r"v\d+$", "", link),
                   item.findtext("{*}summary"), False)


PLATFORM = re.compile(
    r"\bleos?\b|low[- ]earth[- ]orbit|starlink|oneweb|orbcomm|iridium|globalstar|"
    r"centispace|xona|celeste|\bntn\b|mega[- ]?constellation|低轨|低軌|星链|铱星|微厘空间")
TOPICS = {
    "Doppler": r"doppler|fdoa|range[- ]?rate|多普勒",
    "range": r"pseudo[- ]?range|tdoa|ranging|\btoa\b|delay|伪距|测距|到达时间",
    "phase": r"carrier[- ]?phase|ambiguity|载波|模糊度",
    "orbit": r"ephemer|orbit determination|orbit prediction|\bodts\b|\bpod\b|星历|定轨",
    "time": r"timing|clock|time transfer|synchro|授时|钟差|同步",
    "GNSS": r"\bppp|\brtk|gnss|\bgps\b|beidou|bds[- ]?3|北斗|精密单点",
    "fusion": r"\bins\b|inertial|odometry|factor graph|\bimu\b|惯导|惯性|组合导航",
    "network": r"differential|network[- ]aided|multi[- ]station|差分|多站",
    "signal": r"signal acquisition|edge pilot|broadcast control|frame timing|信号捕获",
    "angle": r"direction.of.arrival|angle.of.arrival|\bdoa\b|\baoa\b|到达角",
    "integrity": r"integrity|reliability|完好性",
}
TASK = re.compile(r"\bpnt\b|navigat|positioning|locali[sz]ation|定位|导航")
EXCLUDE = re.compile(
    r"ionospheric occultation|radio occultation|reflectometry|gnss-r\b|"
    r"resource allocation|routing protocol|earth observation images|precipitation|"
    r"iridium[- ]catal|iridium complex|quantum clock|frame dragging|"
    r"bistatically reflected|occultation results|tomography|handover timing prediction|"
    r"imaging of the ionosphere|bottomside ionospheric|laser scanning for fast|"
    r"geolocation of (terrestrial|broadcast)|positioning of leo satellites using star images")

# Literal mentions in the title or abstract, never an inference of demonstrated performance.
CUES = {
    "LS": r"least[- ]squares?|\b(?:w?n?ls|wnbls)\b|最小二乘",
    "KF": r"kalman|\b(?:ekf|ukf|kf|eskf)\b|卡尔曼",
    "graph": r"factor[- ]graph|\bfgo\b|因子图",
    "particle": r"particle[- ]filter|粒子滤波",
    "ML-est": r"maximum[- ]likelihood|极大似然|最大似然",
    "learning": r"deep learning|machine learning|neural network|\blstm\b|神经网络",
    "STAN": r"simultaneous tracking and navigation|\bstan\b",
    "DOP": r"\b(?:gdop|pdop|hdop|vdop)\b|dilution of precision",
    "bounds": r"cram[eé]r.{1,5}rao|\bcrlb\b|\bcrb\b",
    "integer": r"\blambda\b|ambiguity (?:fixing|resolution)|模糊度固定",
    "simulation": r"\bsimulat(?:e[ds]?|i(?:on|ons|ng))\b|monte carlo|仿真",
    "field": r"live signals?|field (?:experiments?|test|trial)|real[- ](?:world |measured )?"
             r"(?:data|signals?|observations?|measurements?)|collected signals?|实测",
    "cm": r"\bcentimet(?:er|re)s?\b|(?<![a-z])cm\b|厘米",
}


def clean(text):
    return " ".join(unicodedata.normalize(
        "NFKC", html.unescape(re.sub(r"<[^>]+>", "", text or ""))).split())


def candidates(records):
    # Match either DOI or title. A late record can bridge two earlier groups.
    groups, keys, withdrawn = {}, {}, set()
    for source, (title, date, doi, link, abstract, retracted) in records:
        title = clean(title)
        norm = title.casefold()
        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", (doi or "").strip().lower())
        ids = {"title:" + re.sub(r"[\W_]+", "", norm)} if title else set()
        if doi:
            ids.add("doi:" + doi)
        if retracted:
            withdrawn.update(ids)
            continue
        if not date or date > CUTOFF or not PLATFORM.search(norm) or EXCLUDE.search(norm):
            continue
        tags = {tag for tag, pattern in TOPICS.items() if re.search(pattern, norm)}
        if not tags and not TASK.search(norm):
            continue
        links = {"https://doi.org/" + doi if doi else link}
        if source.startswith("ax"):
            links.add(link)
        abstract = clean(abstract)
        haystack = norm + " " + abstract.casefold()
        cues = {label for label, pattern in CUES.items() if re.search(pattern, haystack)}
        fields = [ids, {title}, {date}, links, {source}, tags, {bool(abstract)}, cues]
        for key in {keys[i] for i in ids if i in keys}:
            for merged, prior in zip(fields, groups.pop(key)):
                merged.update(prior)
        key = min(ids)
        groups[key] = fields
        keys.update(dict.fromkeys(ids, key))

    for ids, titles, dates, links, sources, tags, abstracts, cues in groups.values():
        if not ids.intersection(withdrawn):
            yield (min(dates), min(titles), ",".join(sorted(tags)) or "general",
                   int(any(abstracts)), " ".join(sorted(links)), ",".join(sorted(sources)),
                   ",".join(sorted(cues)) or "-")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("target/leo-research"))
    parser.add_argument("--fetch", action="store_true", help="download missing responses")
    parser.add_argument("--output", type=Path, default=Path("target/leo-pnt-catalog.tsv"))
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    counts = Counter()

    def records():
        for name, url, params in searches():
            path = args.cache / name
            if args.fetch and not path.exists():
                fetch(path, url, params)
                time.sleep(4 if name.startswith("ax") else 1.1)
            for record in parse(name, path.read_bytes()):
                counts[name[:2]] += 1
                yield path.stem, record

    rows = sorted(candidates(records()), reverse=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["first_date", "title", "topics", "has_abstract", "links", "queries", "mentions"])
        writer.writerows(rows)
    print(dict(counts), "total", sum(counts.values()), "candidates", len(rows),
          "with abstract", sum(row[3] for row in rows))


if __name__ == "__main__":
    main()
