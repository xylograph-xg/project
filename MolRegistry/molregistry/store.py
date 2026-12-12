import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False)


class Registry:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / "registry.sqlite", timeout=60)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        scripts = sorted(Path(__file__).with_name("migrations").glob("*.sql"))
        if self.db.execute("PRAGMA user_version").fetchone()[0] == len(scripts):
            return
        self.db.execute("BEGIN IMMEDIATE")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(scripts):
            raise ValueError("数据库版本高于程序版本")
        for i, path in enumerate(scripts, 1):
            if i > version:
                for stmt in path.read_text(encoding="utf-8").split(";"):
                    if stmt.strip():
                        self.db.execute(stmt)
                self.db.execute(f"PRAGMA user_version={i}")
        self.db.commit()

    def put_stream(self, stream):
        base = self.root / "objects"
        base.mkdir(exist_ok=True)
        hashobj = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=base, delete=False) as tmp:
            path = Path(tmp.name)
            try:
                while chunk := stream.read(1024 * 1024):
                    hashobj.update(chunk)
                    tmp.write(chunk)
            except BaseException:
                tmp.close()
                path.unlink()
                raise
        digest = hashobj.hexdigest()
        dest = base / digest[:2] / digest
        dest.parent.mkdir(exist_ok=True)
        size = path.stat().st_size
        os.replace(path, dest)
        self.db.execute(
            "INSERT OR IGNORE INTO files VALUES(?,?,?)",
            (digest, dest.relative_to(self.root).as_posix(), size),
        )
        return digest

    def put(self, data):
        from io import BytesIO

        return self.put_stream(BytesIO(data))

    def source(self, locator, digest):
        self.db.execute(
            "INSERT OR IGNORE INTO sources(locator,file_hash) VALUES(?,?)",
            (locator, digest),
        )
        return self.db.execute(
            "SELECT id FROM sources WHERE locator=? AND file_hash=?", (locator, digest)
        ).fetchone()[0]

    def issue(self, mid, src, subject, reason):
        self.db.execute(
            "INSERT INTO review_records(molecule_id,source,subject,reason) VALUES(?,?,?,?)",
            (mid, src, subject, reason),
        )

    def verify(self):
        if (
            self.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            or self.db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("SQLite 完整性检查失败")
        for digest, rel, size in self.db.execute("SELECT * FROM files"):
            if not re.fullmatch("[0-9a-f]{64}", digest):
                raise ValueError("无效对象摘要")
            path = self.root / rel
            if path.resolve() != self.root / "objects" / digest[:2] / digest:
                raise ValueError(f"无效对象路径 {rel}")
            with path.open("rb") as f:
                if (
                    path.stat().st_size != size
                    or hashlib.file_digest(f, "sha256").hexdigest() != digest
                ):
                    raise ValueError(f"文件损坏 {rel}")

    def snapshot(self, destination):
        dest = Path(destination).resolve()
        if (
            dest.exists()
            or self.root == dest
            or (self.root in dest.parents and self.root / "backups" not in dest.parents)
        ):
            raise ValueError("备份/恢复需要新目录，可在 backups 子目录或数据根以外")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as td:
            staging = Path(td) / "snapshot"
            staging.mkdir()
            copy = sqlite3.connect(staging / "registry.sqlite")
            self.db.backup(copy)
            copy.close()
            out = Registry(staging)
            for (digest,) in out.db.execute("SELECT sha256 FROM files"):
                if not re.fullmatch("[0-9a-f]{64}", digest):
                    raise ValueError("无效快照摘要")
                rel = Path("objects") / digest[:2] / digest
                (staging / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self.root / rel, staging / rel)
            out.verify()
            out.db.close()
            staging.rename(dest)
        return str(dest)
