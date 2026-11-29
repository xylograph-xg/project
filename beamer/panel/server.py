"""Local Beamer editor. TeX is the source of truth; previews come from XeLaTeX."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
PANEL = Path(__file__).resolve().parent
SHARED = ROOT.parent / "tools/visual_panel/src/panel.js"
OVERRIDES = "visual-adjustments.tex"
BP = 72 / 72.27 / 65536
KEY = r"[A-Za-z0-9_.:-]+"
NUMBER = r"-?\d+(?:\.\d+)?"
ADJUST = re.compile(rf"\\YanYuanAdjust\{{({KEY})\}}\{{({NUMBER})\}}\{{({NUMBER})\}}\{{({NUMBER})\}}")
FORMAT = re.compile(rf"\\YanYuanFormat\{{({KEY})\}}\{{({NUMBER})\}}\{{([012])\}}\{{([012])\}}")
TEXT_SETTING = re.compile(rf"\\YanYuan(Heading|Copy)\{{({KEY})\}}\{{(.*)\}}")
ESC = {c: "\\" + c for c in "#$%&_{}"}
ESC.update({"\\": r"\textbackslash{}", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}"})
ESC["\n"] = r"\par{}"
UNESC = {v: k for k, v in ESC.items()}


class Conflict(Exception):
    pass


def settings(root):
    regions, titles, copies, formats = {}, {}, {}, {}
    path = root / OVERRIDES
    for line in (path.read_text() if path.exists() else "").splitlines():
        if not line.strip() or line.startswith("%"):
            continue
        if match := ADJUST.fullmatch(line):
            regions[match[1]] = list(map(float, match.groups()[1:]))
        elif match := FORMAT.fullmatch(line):
            formats[match[1]] = [float(match[2]), int(match[3]), int(match[4])]
        elif match := TEXT_SETTING.fullmatch(line):
            target = titles if match[1] == "Heading" else copies
            target[match[2]] = re.sub("|".join(map(re.escape, UNESC)), lambda m: UNESC[m[0]], match[3])
        else:
            raise ValueError(f"{OVERRIDES} 含有未识别的手写设置，请先核对。")
    return {"regions": regions, "titles": titles, "copies": copies, "formats": formats}


def encode(values):
    lines = ["% 燕园排版微调；偏移以 PDF 点计，正方向向右、向下。"]
    for key, (x, y, scale) in sorted(values["regions"].items()):
        lines.append(r"\YanYuanAdjust" + f"{{{key}}}{{{x:.4f}}}{{{y:.4f}}}{{{scale:.4f}}}")
    for field, command in [("titles", "Heading"), ("copies", "Copy")]:
        for key, value in sorted(values[field].items()):
            escaped = "".join(ESC.get(c, c) for c in value)
            lines.append(r"\YanYuan" + command + f"{{{key}}}{{{escaped}}}")
    for key, (size, weight, shape) in sorted(values["formats"].items()):
        lines.append(r"\YanYuanFormat" + f"{{{key}}}{{{size:g}}}{{{weight}}}{{{shape}}}")
    return "\n".join(lines) + "\n"


def read_pages(folder, view):
    with pymupdf.open(folder / (view + ".pdf")) as doc:
        pages = []
        for i, page in enumerate(doc):
            w, h = page.rect.width, page.rect.height
            rules = (d["rect"].y0 for d in page.get_drawings() if d["rect"].width > .8*w
                     and d["rect"].height < 1 and d["rect"].y0 > 26)
            title = page.get_textbox(pymupdf.Rect(0, 23, w, next(rules, 54))).strip().replace("\n", " ")
            pages.append(dict(width=w, height=h, title=title, regions=[]))
    for line in (folder / (view + ".regions")).read_text().splitlines():
        identity, role, *coords = line.rsplit("|", 6)
        num, key, label = identity.split("|", 2)
        page = pages[int(num) - 1]
        x, y, w, ascent, depth = (int(v) * BP for v in coords)
        page["regions"].append(dict(key=key, label=label, editable=role in ("YanText","YanFinding"), x=x, y=page["height"]-y-ascent,
                                    w=w, h=ascent+depth))
    return pages


def compile_report(root, output):
    run = subprocess.run([str(root / "build.sh")], cwd=root, env={**os.environ, "YANYUAN_BUILD_DIR": str(output)},
                         capture_output=True, text=True, timeout=180)
    if run.returncode:
        raise ValueError("编译失败\n" + (run.stdout + run.stderr)[-2400:])


def source_files():
    return sorted(p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts
                  and (p.suffix in {".tex", ".sty", ".cls", ".bib", ".bst", ".png", ".jpg", ".jpeg", ".pdf", ".csv", ".dat"} or "assets" in p.relative_to(ROOT).parts
                       or p.name == "build.sh"))


def revision():
    digest = hashlib.sha256()
    for path in source_files():
        digest.update(os.fsencode(path.relative_to(ROOT)) + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


@contextlib.contextmanager
def source_lock():
    fd = os.open(ROOT, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


class Editor:
    def __init__(self, output):
        self.output = output
        self.lock = threading.Lock()
        self.compiled = None
        self.refresh()

    def refresh(self):
        version = revision()
        if self.compiled != version:
            compile_report(ROOT, self.output)
            if version != revision():
                raise Conflict("编译期间源码有更新，请刷新面板。")
            self.compiled = version

    def state(self):
        values = settings(ROOT)
        pages = {v: read_pages(self.output, v) for v in ("presentation", "main")}
        with pymupdf.open(self.output / "presentation.pdf") as pdf:
            for page, data in zip(pdf, pages["presentation"]):
                for region in data["regions"]:
                    if region["editable"]:
                        dx, dy, scale = values["regions"].get(region["key"], (0, 0, 1))
                        x, y = region["x"] + dx, region["y"] + dy
                        rect = pymupdf.Rect(x-1, y-1, x+region["w"]*scale+1, y+region["h"]*scale+1)
                        region["text"] = page.get_textbox(rect).strip()
        return dict(revision=self.compiled, values=values, pages=pages)

    def save(self, payload):
        if payload.get("revision") != self.compiled or revision() != self.compiled:
            raise Conflict("源码或微调已更新。请刷新面板后核对当前版本。")
        state = self.state()
        values = state["values"]
        keys = {r["key"] for p in state["pages"]["presentation"] for r in p["regions"]}
        for key, v in payload["regions"].items():
            if key not in keys or not re.fullmatch(KEY, key):
                raise ValueError("未知的区域")
            if v is None:
                values["regions"].pop(key, None)
            elif (isinstance(v, list) and len(v) == 3 and all(type(n) in (int, float) and math.isfinite(n) for n in v)
                  and max(abs(v[0]), abs(v[1])) <= 500 and .1 <= v[2] <= 4):
                values["regions"][key] = v
            else:
                raise ValueError("区域偏移或缩放超出范围")
        labels = {key.rsplit(".", 2)[0] for key in keys}
        for key, title in payload["titles"].items():
            if key not in labels or not re.fullmatch(KEY, key):
                raise ValueError("未知的页标题")
            if title is None:
                values["titles"].pop(key, None)
            elif isinstance(title, str) and title.strip() and len(title) <= 180 and all(c.isprintable() for c in title):
                values["titles"][key] = title
            else:
                raise ValueError("请输入单行标题（最多 180 字）")
        editable = {r["key"] for p in state["pages"]["presentation"] for r in p["regions"] if r["editable"]}
        for key, copy in payload.get("copies", {}).items():
            if key not in editable or not re.fullmatch(KEY, key):
                raise ValueError("该区域使用专用图表或公式排版")
            if copy is None:
                values["copies"].pop(key, None)
            elif (isinstance(copy, str) and copy.strip() and len(copy) <= 2000
                  and all(c == "\n" or c.isprintable() for c in copy)):
                values["copies"][key] = copy
            else:
                raise ValueError("说明文字限 2000 字，可用换行分段")
        format_keys = {"title." + label for label in labels} | {"copy." + key for key in editable}
        for key, style in payload.get("formats", {}).items():
            if key not in format_keys or not re.fullmatch(KEY, key):
                raise ValueError("请选择可编辑的标题或说明文字")
            if style is None:
                values["formats"].pop(key, None)
                continue
            if not isinstance(style, list) or len(style) != 3:
                raise ValueError("文字格式无效")
            size, weight, shape = style
            if (type(size) not in (int, float) or not (size == 0 or 1 <= size <= 120)
                    or any(type(v) is not int or v not in (0, 1, 2) for v in (weight, shape))):
                raise ValueError("字号可留空或填 1 至 120 pt，字重和字形须从列表选择")
            values["formats"][key] = [round(size, 2), weight, shape]
        with tempfile.TemporaryDirectory(dir=self.output) as temp:
            stage = Path(temp) / "source"
            for src in source_files():
                dest = stage / src.relative_to(ROOT)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
            (stage / OVERRIDES).write_text(encode(values))
            built = Path(temp) / "build"
            compile_report(stage, built)
            for view in ("presentation", "main"):
                read_pages(built, view)
            # Different build directories may edit the same report. Serialize promotion at the source.
            with source_lock():
                if revision() != self.compiled:
                    raise Conflict("编译期间源码有更新，请刷新面板后核对。")
                # The single source file is authoritative, normal startup rebuilds derived files.
                with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as pending:
                    pending.write((stage / OVERRIDES).read_bytes())
                os.replace(pending.name, ROOT / OVERRIDES)
                for view in ("presentation", "main"):
                    for ext in (".pdf", ".regions"):
                        os.replace(built / (view + ext), self.output / (view + ext))
                self.compiled = revision()

        return self.state()


class Handler(BaseHTTPRequestHandler):
    def send(self, data, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.authority:
            return self.send_error(403)
        path = urlsplit(self.path).path
        files = {"/": (PANEL/"index.html", "text/html"), "/editor.js": (PANEL/"editor.js", "text/javascript"),
                 "/panel.js": (SHARED, "text/javascript"), "/style.css": (PANEL/"style.css", "text/css")}
        if path in files:
            file, mime = files[path]
            return self.send(file.read_bytes(), mime + "; charset=utf-8")
        editor = self.server.editor
        try:
            with editor.lock:
                if path == "/state":
                    editor.refresh()
                    return self.send(json.dumps(editor.state()).encode(), "application/json")
                if m := re.fullmatch(r"/(presentation|main)\.pdf", path):
                    return self.send((editor.output / (m[1]+".pdf")).read_bytes(), "application/pdf")
                if m := re.fullmatch(r"/image/(presentation|main)/(\d+)", path):
                    with pymupdf.open(editor.output/(m[1]+".pdf")) as doc:
                        page = doc[int(m[2])]
                        data = page.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5)).tobytes("png")
                    return self.send(data, "image/png")
        except (ValueError, IndexError, Conflict, subprocess.TimeoutExpired, OSError) as exc:
            return self.send(str(exc).encode(), "text/plain; charset=utf-8", 400)
        self.send_error(404)

    def do_POST(self):
        if (self.path != "/save" or self.headers.get("Host") != self.server.authority
                or self.headers.get("Origin") != "http://" + self.server.authority
                or self.headers.get_content_type() != "application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 256000:
                raise ValueError("请求大小错误")
            payload = json.loads(self.rfile.read(size))
            with self.server.editor.lock:
                result = self.server.editor.save(payload)
            self.send(json.dumps(result).encode(), "application/json")
        except (Conflict, KeyError, ValueError, TypeError, AttributeError, subprocess.TimeoutExpired, OSError) as exc:
            self.send(str(exc).encode(), "text/plain; charset=utf-8", 409 if isinstance(exc, Conflict) else 400)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    output = Path(os.environ.get("YANYUAN_BUILD_DIR", Path.home()/"process"/ROOT.name/"build")).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if output.is_relative_to(ROOT):
        parser.error("构建目录应位于项目外")
    with (output/".editor.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            url = lock.read().strip()
            if url and not args.no_open:
                webbrowser.open(url)
            print(url or "面板正在启动")
            return
        lock.seek(0)
        lock.truncate()
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.authority = f"127.0.0.1:{server.server_port}"
            server.editor = Editor(output)
            url = "http://" + server.authority
            lock.write(url)
            lock.flush()
            print(url, flush=True)
            if not args.no_open:
                webbrowser.open(url)
            with contextlib.suppress(KeyboardInterrupt):
                server.serve_forever()


if __name__ == "__main__":
    main()
