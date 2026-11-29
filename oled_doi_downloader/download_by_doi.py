import hashlib
import json
import os
from tempfile import NamedTemporaryFile
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

import requests

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_ROOT = (Path.home() / "process" / "oled_doi_downloader"
               if BASE_DIR.parent == Path.home() / "project" else BASE_DIR)
PAPERS_DIR = OUTPUT_ROOT / "papers"
DATA_DIR = OUTPUT_ROOT / "data"
QUEUE_FILE = DATA_DIR / "institution_queue.jsonl"

PAPERS_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "OLED-DOI-Downloader/0.1 (personal academic literature workflow)"
}

def normalize_doi(doi: str) -> str:
    doi = doi.strip()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi, flags=re.I)
    doi = re.sub(r"^doi:\s*", "", doi, flags=re.I)
    return doi.strip()

def safe_filename(text: str) -> str:
    text = re.sub(r'[\\/:*?"<>|]+', "_", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:180] if text else "paper"

def get_openalex_work(doi: str) -> dict:
    url = f"https://api.openalex.org/works/https://doi.org/{quote(doi, safe='')}"
    r = requests.get(url, headers=HEADERS, timeout=30)
    if r.status_code == 404:
        raise RuntimeError("OpenAlex 中未找到这个 DOI。")
    r.raise_for_status()
    return r.json()

def collect_pdf_candidates(work: dict):
    candidates = []
    for key in ("best_oa_location", "primary_location"):
        loc = work.get(key) or {}
        if loc.get("pdf_url"):
            candidates.append(loc["pdf_url"])
    for loc in work.get("locations") or []:
        if loc and loc.get("pdf_url"):
            candidates.append(loc["pdf_url"])

    # 去重并保持顺序
    seen = set()
    out = []
    for url in candidates:
        if url and url not in seen:
            seen.add(url)
            out.append(url)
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


def download_pdf(url: str, output: Path) -> bool:
    temporary = None
    try:
        with requests.get(url, headers=HEADERS, timeout=60, stream=True, allow_redirects=True) as response:
            response.raise_for_status()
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
        if not complete_pdf(temporary):
            return False
        temporary.replace(output)
        return True
    except (requests.RequestException, OSError, ValueError):
        return False
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def queue_for_institution(work: dict, doi: str):
    record = {
        "doi": doi,
        "title": work.get("title"),
        "year": work.get("publication_year"),
        "openalex_id": work.get("id"),
        "doi_url": f"https://doi.org/{doi}",
        "status": "institution_required"
    }
    previous = QUEUE_FILE.read_bytes() if QUEUE_FILE.exists() else b""
    for line in previous.splitlines():
        if line.strip() and str(json.loads(line).get("doi", "")).lower() == doi.lower():
            return record
    temporary = None
    try:
        with NamedTemporaryFile(dir=QUEUE_FILE.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(previous)
            if previous and not previous.endswith(b"\n"):
                stream.write(b"\n")
            stream.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(QUEUE_FILE)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return record

def read_doi():
    if len(sys.argv) >= 2:
        doi = " ".join(sys.argv[1:])
    else:
        doi = input("请输入 DOI：").strip()

    doi = normalize_doi(doi)
    if not doi:
        print("没有输入 DOI。")
        sys.exit(1)

    return doi


def run(doi):
    print(f"\n[1/3] 查询 DOI: {doi}")
    try:
        work = get_openalex_work(doi)
    except Exception as e:
        print(f"查询失败：{e}")
        sys.exit(1)

    title = work.get("title") or doi
    print(f"标题：{title}")

    base_name = safe_filename(f"{work.get('publication_year') or ''} - {title}")
    key = hashlib.sha256(doi.lower().encode("utf-8")).hexdigest()[:16]
    base_name = base_name.encode("utf-8")[:220].decode("utf-8", "ignore")
    output = PAPERS_DIR / f"{base_name} - {key}.pdf"
    if complete_pdf(output):
        print(f"[3/3] 已有完整 PDF：{output.relative_to(OUTPUT_ROOT)}")
        return

    candidates = collect_pdf_candidates(work)
    if candidates:
        print(f"[2/3] 找到 {len(candidates)} 个开放获取 PDF 候选地址。")
        for i, url in enumerate(candidates, 1):
            print(f"尝试 {i}/{len(candidates)}：{url}")
            if download_pdf(url, output):
                print(f"[3/3] 下载成功：{output.relative_to(OUTPUT_ROOT)}")
                return

        print("开放获取地址存在，但自动下载均失败。")
    else:
        print("[2/3] OpenAlex 未返回可直接下载的开放获取 PDF。")

    record = queue_for_institution(work, doi)
    print(f"[3/3] 已加入机构权限队列：{QUEUE_FILE.relative_to(OUTPUT_ROOT)}")
    print(f"DOI 页面：{record['doi_url']}")
    print("说明：脚本不会绕过 CARSI、CAPTCHA 或出版社反爬；需要机构权限的文献留待后续集中处理。")

def main():
    doi = read_doi()
    dataset = hashlib.sha256(os.fsencode(DATA_DIR.resolve())).hexdigest()[:16]
    runtime = Path.home() / "process" / "oled_doi_downloader" / dataset
    runtime.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(runtime / "writer.sqlite3", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower():
                raise
            print("同一目录已有任务在运行。", file=sys.stderr)
            return 1
        return run(doi)


if __name__ == "__main__":
    raise SystemExit(main())
