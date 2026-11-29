from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from tempfile import NamedTemporaryFile
import re
import sqlite3
import sys
from contextlib import closing
import time
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE = Path(__file__).resolve().parent
OUTPUT_ROOT = (Path.home() / "process" / "oled_literature_traverser"
               if BASE.parent == Path.home() / "project" else BASE)
INPUT = BASE / "input" / "seed_doi.csv"
CONFIG_PATH = BASE / "config.json"
PDF_DIR = OUTPUT_ROOT / "papers" / "pdf"
SUPP_DIR = OUTPUT_ROOT / "papers" / "supplements"
DATA_DIR = OUTPUT_ROOT / "data"
LOG_DIR = OUTPUT_ROOT / "logs"

VISITED_CSV = DATA_DIR / "visited.csv"
DISCOVERED_CSV = DATA_DIR / "discovered.csv"
INSTITUTION_QUEUE = DATA_DIR / "institution_queue.jsonl"
FAILED_QUEUE = DATA_DIR / "failed.jsonl"
LOG_FILE = LOG_DIR / "run.log"

for p in [PDF_DIR, SUPP_DIR, DATA_DIR, LOG_DIR]:
    p.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "OLED-Literature-Traverser/0.2 (personal academic research workflow)"
}

def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")

def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)

CFG = load_config()
MAX_DEPTH = int(CFG.get("max_depth", 3))
MAX_PAPERS = int(CFG.get("max_papers", 100))
MAX_RELATED = int(CFG.get("max_related_per_paper", 5))
TIMEOUT = int(CFG.get("request_timeout_seconds", 30))
SLEEP = float(CFG.get("sleep_between_requests_seconds", 0.8))
DOWNLOAD_OA = bool(CFG.get("download_open_access_pdf", True))
TRY_SUPP = bool(CFG.get("try_public_supplement_links", True))

SESSION = requests.Session()
SESSION.headers.update(HEADERS)

def polite_get(url: str, **kwargs):
    time.sleep(SLEEP)
    return SESSION.get(url, timeout=TIMEOUT, allow_redirects=True, **kwargs)

def normalize_doi(value: str | None) -> str | None:
    if not value:
        return None
    s = value.strip()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s, flags=re.I)
    s = re.sub(r"^doi:\s*", "", s, flags=re.I)
    return s.strip().lower() or None

def doi_url(doi: str) -> str:
    return "https://doi.org/" + doi

def safe_name(text: str, max_len: int = 150) -> str:
    text = re.sub(r'[\\/:*?"<>|]+', "_", text)
    text = re.sub(r"\s+", " ", text).strip(" ._")
    if len(text) > max_len:
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]
        text = text[: max_len - 9].rstrip() + "_" + digest
    return text or "paper"

def read_seed_dois() -> list[str]:
    if not INPUT.exists():
        raise FileNotFoundError(f"找不到种子 DOI 表：{INPUT}")
    out = []
    with INPUT.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            doi = normalize_doi(row.get("doi"))
            if doi:
                out.append(doi)
    return out

def openalex_by_doi(doi: str) -> dict[str, Any]:
    url = f"https://api.openalex.org/works/https://doi.org/{quote(doi, safe='')}"
    r = polite_get(url)
    if r.status_code == 404:
        raise RuntimeError("OpenAlex 中未找到 DOI")
    r.raise_for_status()
    return r.json()

def openalex_by_id(openalex_id: str) -> dict[str, Any] | None:
    work_id = openalex_id.rstrip("/").rsplit("/", 1)[-1]
    if not re.fullmatch(r"W[0-9]+", work_id):
        return None
    r = polite_get(f"https://api.openalex.org/works/{work_id}")
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()

def crossref_by_doi(doi: str) -> dict[str, Any] | None:
    url = f"https://api.crossref.org/works/{quote(doi, safe='')}"
    try:
        r = polite_get(url)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return (r.json() or {}).get("message")
    except Exception:
        return None

def metadata_from_openalex(work: dict[str, Any], doi: str) -> dict[str, Any]:
    primary = work.get("primary_location") or {}
    source = primary.get("source") or {}
    return {
        "doi": doi,
        "openalex_id": work.get("id"),
        "title": work.get("title") or "",
        "year": work.get("publication_year") or "",
        "type": work.get("type") or "",
        "journal": source.get("display_name") or "",
        "landing_page_url": primary.get("landing_page_url") or doi_url(doi),
        "is_oa": (work.get("open_access") or {}).get("is_oa", False),
        "cited_by_count": work.get("cited_by_count", 0),
    }

def oa_pdf_candidates(work: dict[str, Any]) -> list[str]:
    candidates = []
    for key in ("best_oa_location", "primary_location"):
        loc = work.get(key) or {}
        if loc.get("pdf_url"):
            candidates.append(loc["pdf_url"])
    for loc in work.get("locations") or []:
        if loc and loc.get("pdf_url"):
            candidates.append(loc["pdf_url"])
    seen, out = set(), []
    for u in candidates:
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out

def complete_pdf(path: Path) -> bool:
    try:
        with path.open("rb") as source:
            if b"%PDF-" not in source.read(1024):
                return False
            size = source.seek(0, os.SEEK_END)
            source.seek(max(0, size - 1024))
            return source.read().rstrip().endswith(b"%%EOF")
    except OSError:
        return False


def download_file(url: str, output: Path, *, pdf: bool) -> bool:
    temporary = None
    try:
        with polite_get(url, stream=True) as response:
            response.raise_for_status()
            if not pdf and "text/html" in response.headers.get("Content-Type", "").lower():
                return False
            with NamedTemporaryFile(dir=output.parent, prefix=".download-", suffix=".part", delete=False) as stream:
                temporary = Path(stream.name)
                for chunk in response.iter_content(256 * 1024):
                    stream.write(chunk)
                length = response.headers.get("Content-Length")
                if length and not response.headers.get("Content-Encoding") and stream.tell() != int(length):
                    return False
                if stream.tell() == 0:
                    return False
                stream.flush()
                os.fsync(stream.fileno())
        if pdf and not complete_pdf(temporary):
            return False
        temporary.replace(output)
        return True
    except (requests.RequestException, OSError, ValueError):
        return False
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def download_pdf(url: str, out: Path) -> bool:
    return download_file(url, out, pdf=True)


def download_any_public_file(url: str, out: Path) -> bool:
    return download_file(url, out, pdf=out.suffix.lower() == ".pdf")


def extension_from_url(url: str) -> str:
    path = urlparse(url).path
    ext = Path(path).suffix
    if ext and len(ext) <= 8:
        return ext
    return ".bin"

def supplementary_from_crossref(cr: dict[str, Any] | None) -> list[str]:
    """Crossref relation metadata is inconsistent; collect URL-like supplement relations if present."""
    if not cr:
        return []
    rel = cr.get("relation") or {}
    urls = []
    for key, items in rel.items():
        if "supp" not in key.lower():
            continue
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            val = item.get("id") or item.get("url")
            if isinstance(val, str) and val.startswith("http"):
                urls.append(val)
    return urls

def supplementary_from_public_landing_page(url: str) -> list[str]:
    """
    Fetch only a normally accessible public landing page and find explicit
    supplementary/supporting-information links. Does not log in, solve CAPTCHA,
    alter cookies, or bypass access controls.
    """
    if not url or not TRY_SUPP:
        return []
    try:
        r = polite_get(url)
        if r.status_code != 200:
            return []
        ctype = (r.headers.get("Content-Type") or "").lower()
        if "html" not in ctype:
            return []
        soup = BeautifulSoup(r.text, "html.parser")
        keys = ("supplement", "supporting information", "supporting-info", "supp info", "supp.")
        out, seen = [], set()
        for a in soup.find_all("a", href=True):
            text = " ".join(a.stripped_strings).lower()
            href = a.get("href", "")
            hay = (text + " " + href.lower())
            if not any(k in hay for k in keys):
                continue
            abs_url = urljoin(r.url, href)
            if abs_url.startswith("http") and abs_url not in seen:
                seen.add(abs_url)
                out.append(abs_url)
        return out[:10]
    except Exception:
        return []

def related_dois(work: dict[str, Any]) -> list[tuple[str, str]]:
    out = []
    for openalex_id in (work.get("related_works") or [])[: max(MAX_RELATED * 3, 10)]:
        try:
            rw = openalex_by_id(openalex_id)
            if not rw:
                continue
            doi = normalize_doi(rw.get("doi"))
            if doi:
                out.append((doi, openalex_id))
                if len(out) >= MAX_RELATED:
                    break
        except Exception:
            continue
    return out

VISITED_FIELDS = [
    "doi", "title", "year", "journal", "depth", "parent_doi",
    "is_oa", "pdf_status", "supplement_count", "related_count",
    "cited_by_count", "landing_page_url", "openalex_id"
]
DISCOVERED_FIELDS = [
    "doi", "parent_doi", "depth", "source"
]

def process_one(doi: str, depth: int, parent_doi: str | None, rows) -> list[str]:
    log(f"处理 depth={depth}: {doi}")
    try:
        work = openalex_by_doi(doi)
    except Exception as e:
        rows[FAILED_QUEUE].append({
            "doi": doi, "depth": depth, "parent_doi": parent_doi,
            "stage": "openalex", "error": str(e)
        })
        log(f"  失败：{e}")
        return []

    meta = metadata_from_openalex(work, doi)
    title = meta["title"]
    stem = safe_name(f"{meta['year']} - {title}")

    key = hashlib.sha256(doi.lower().encode("utf-8")).hexdigest()[:16]
    stem = stem.encode("utf-8")[:220].decode("utf-8", "ignore")
    out = PDF_DIR / f"{stem} - {key}.pdf"
    pdf_status = "not_found"
    if complete_pdf(out):
        pdf_status = "already_exists"
    elif DOWNLOAD_OA:
        for pdf_url in oa_pdf_candidates(work):
            log(f"  尝试 OA PDF: {pdf_url}")
            if download_pdf(pdf_url, out):
                pdf_status = "downloaded"
                log(f"  PDF 已保存：{out.relative_to(OUTPUT_ROOT)}")
                break

    if pdf_status == "not_found":
        rows[INSTITUTION_QUEUE].append({
            "doi": doi,
            "title": title,
            "year": meta["year"],
            "landing_page_url": meta["landing_page_url"],
            "status": "institution_or_manual_required"
        })

    # Supplements: Crossref relation + explicit links on public landing page.
    supp_urls = []
    cr = crossref_by_doi(doi)
    supp_urls.extend(supplementary_from_crossref(cr))
    supp_urls.extend(supplementary_from_public_landing_page(meta["landing_page_url"]))
    # dedupe
    supp_urls = list(dict.fromkeys(supp_urls))

    supp_count = 0
    if supp_urls:
        paper_supp_dir = SUPP_DIR / safe_name(doi.replace("/", "_"), 80)
        paper_supp_dir.mkdir(parents=True, exist_ok=True)
        for url in supp_urls:
            ext = extension_from_url(url)
            url_key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
            out = paper_supp_dir / f"supp_{url_key}{ext}"
            if out.is_file() and out.stat().st_size and (ext.lower() != ".pdf" or complete_pdf(out)):
                supp_count += 1
                continue
            log(f"  尝试公开补充材料：{url}")
            if download_any_public_file(url, out):
                supp_count += 1
                log(f"  补充材料已保存：{out.relative_to(OUTPUT_ROOT)}")

    rels = related_dois(work) if depth < MAX_DEPTH else []
    for rdoi, _ in rels:
        rows[DISCOVERED_CSV].append({
            "doi": rdoi,
            "parent_doi": doi,
            "depth": depth + 1,
            "source": "OpenAlex related_works"
        })

    row = {
        **meta,
        "depth": depth,
        "parent_doi": parent_doi or "",
        "pdf_status": pdf_status,
        "supplement_count": supp_count,
        "related_count": len(rels),
    }
    rows[VISITED_CSV].append(row)
    return [d for d, _ in rels]

def pending_appends(rows):
    appends = {}
    for path, records in rows.items():
        if not records:
            continue
        offset = path.stat().st_size if path.exists() else 0
        if path.suffix == ".csv":
            text = io.StringIO(newline="")
            fields = VISITED_FIELDS if path == VISITED_CSV else DISCOVERED_FIELDS
            writer = csv.DictWriter(text, fields, extrasaction="ignore")
            if offset == 0:
                text.write("\ufeff")
                writer.writeheader()
            writer.writerows(records)
            content = text.getvalue()
        else:
            content = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records)
        appends[path.name] = [offset, content]
    return appends


def publish_rows(appends):
    # A checkpoint can survive a kill between any two writes, including inside one row.
    for path in (VISITED_CSV, DISCOVERED_CSV, INSTITUTION_QUEUE, FAILED_QUEUE):
        if path.name not in appends:
            continue
        offset, content = appends[path.name]
        payload = content.encode("utf-8")
        with path.open("a+b") as stream:
            end = stream.seek(0, os.SEEK_END)
            if end < offset or end > offset + len(payload):
                raise RuntimeError(f"输出文件长度与断点不符，请核对 {path}")
            stream.seek(offset)
            previous = stream.read()
            if not payload.startswith(previous):
                raise RuntimeError(f"输出文件内容与断点不符，请核对 {path}")
            stream.write(payload[len(previous):])
            stream.flush()
            os.fsync(stream.fileno())


def run(checkpoints) -> int:
    seeds = read_seed_dois()
    if not seeds:
        print("seed_doi.csv 中没有 DOI。")
        return 1

    log("=" * 70)
    log(f"启动：seeds={len(seeds)} max_depth={MAX_DEPTH} max_papers={MAX_PAPERS} max_related={MAX_RELATED}")

    fingerprint = hashlib.sha256(json.dumps([seeds, CFG], sort_keys=True).encode()).hexdigest()
    checkpoints.execute("CREATE TABLE IF NOT EXISTS traversal (inputs TEXT PRIMARY KEY, state TEXT NOT NULL)")
    # Finish any staged output before another input set appends to the same files.
    for inputs, saved in checkpoints.execute("SELECT inputs, state FROM traversal").fetchall():
        state = json.loads(saved)
        if state.get("appends"):
            publish_rows(state.pop("appends"))
            with checkpoints:
                checkpoints.execute("UPDATE traversal SET state=? WHERE inputs=?", (json.dumps(state), inputs))
    saved = checkpoints.execute("SELECT state FROM traversal WHERE inputs=?", (fingerprint,)).fetchone()
    if saved:
        state = json.loads(saved[0])
        q, seen = deque(state["queue"]), set(state["seen"])
        log(f"从断点继续：已处理 {len(seen)} 篇，待处理 {len(q)} 项")
    else:
        q, seen = deque((d, 0, None) for d in seeds), set()

    while q and len(seen) < MAX_PAPERS:
        doi, depth, parent = q.popleft()
        doi = normalize_doi(doi)
        if not doi or doi in seen or depth > MAX_DEPTH:
            continue
        seen.add(doi)
        rows = {path: [] for path in (VISITED_CSV, DISCOVERED_CSV, INSTITUTION_QUEUE, FAILED_QUEUE)}
        children = process_one(doi, depth, parent, rows)
        if depth < MAX_DEPTH:
            for child in children:
                child = normalize_doi(child)
                if child and child not in seen:
                    q.append((child, depth + 1, doi))

        state = {"queue": list(q), "seen": sorted(seen), "appends": pending_appends(rows)}
        with checkpoints:
            checkpoints.execute("INSERT OR REPLACE INTO traversal VALUES (?, ?)", (fingerprint, json.dumps(state)))
        publish_rows(state["appends"])

    with checkpoints:
        checkpoints.execute("DELETE FROM traversal WHERE inputs=?", (fingerprint,))
    log(f"完成：实际处理 {len(seen)} 篇；已见 DOI {len(seen)} 个；队列剩余 {len(q)}")
    log("不会自动绕过 CARSI、CAPTCHA、付费墙或出版社反爬。")
    return 0

def main():
    dataset = hashlib.sha256(os.fsencode(DATA_DIR.resolve())).hexdigest()[:16]
    runtime = Path.home() / "process" / "oled_literature_traverser" / dataset
    runtime.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(runtime / "writer.sqlite3", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower():
                raise
            print("同一目录已有任务在运行。", file=sys.stderr)
            return 1
        with closing(sqlite3.connect(runtime / "traversal.sqlite3")) as checkpoints:
            return run(checkpoints)


if __name__ == "__main__":
    raise SystemExit(main())
