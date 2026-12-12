"""Publish the atlas page and its index through one local generation pointer."""
import hashlib
import os
import tempfile
from pathlib import Path


def write(path, data):
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def publish(out, files):
    generations = out / ".atlas-releases"
    generations.mkdir(exist_ok=True)
    pointer = out / ".atlas-current"
    with tempfile.TemporaryDirectory(dir=generations) as workspace:
        stage = Path(workspace)

        def store(contents):
            sha = hashlib.sha256()
            for name, data in sorted(contents.items()):
                sha.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
            target = generations / sha.hexdigest()
            if target.exists():
                for name, data in contents.items():
                    if (target / name).read_bytes() != data:
                        raise ValueError(f"发布代次损坏：{target / name}")
            else:
                folder = stage / "generation"
                folder.mkdir()
                for name, data in contents.items():
                    previous = pointer / name
                    if previous.is_file() and previous.read_bytes() == data:
                        os.link(previous.resolve(), folder / name)
                    else:
                        write(folder / name, data)
                folder.rename(target)
            return target

        def switch(path, target):
            link = stage / "link"
            link.symlink_to(os.path.relpath(target, path.parent))
            os.replace(link, path)

        target = store(files)
        if not pointer.is_symlink():
            # During migration each legacy name continues to serve its original bytes.
            old = {name: (out / name).read_bytes() for name in files if (out / name).is_file()}
            switch(pointer, store(old) if old else target)
        for name in files:
            public = out / name
            dest = pointer / name
            if not public.is_symlink() or os.readlink(public) != os.path.relpath(dest, out):
                switch(public, dest)
        switch(pointer, target)
