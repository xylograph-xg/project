"""Verified archival of selected input files."""
import hashlib
import os
from core.api import paths__WorkspacePath as Path


def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def move_verified(source,library,expected,guard):
    """Preserve bytes; never overwrite a destination or unlink changed inputs."""
    import tempfile
    import shutil
    source=Path(source);library=Path(library)
    if source.is_symlink() or digest(source)!=expected:raise ValueError('待转移文件指纹变化')
    identity=source.stat()
    guard();library.mkdir(parents=True,exist_ok=True)
    target=library/source.name
    if target.exists() and digest(target)!=expected:
        target=library/(source.stem+'--'+expected[:12]+source.suffix)
    # Independent bytes: edits through an existing source fd cannot alter archive.
    fd,temporary=tempfile.mkstemp(prefix='.archive-',dir=library)
    staging=Path(temporary);holding=None;published=False;committed=False
    try:
        with os.fdopen(fd,'wb') as out, source.open('rb') as inp:
            shutil.copyfileobj(inp,out);out.flush();os.fsync(out.fileno())
        if digest(staging)!=expected:raise ValueError('转移期间文件变化，原文件保留')
        guard()
        # Atomically take custody, then verify what was actually moved. Never
        # unlink a path that another process can replace after our final guard.
        holding=source.parent/('.archive-custody-'+os.urandom(16).hex())
        source.rename(holding)
        def sync_directory(folder):
            fd=os.open(folder,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        sync_directory(source.parent)
        current=holding.lstat()
        if (current.st_dev,current.st_ino)!=(identity.st_dev,identity.st_ino) or holding.is_symlink() or digest(holding)!=expected:
            raise ValueError('转移期间源文件身份变化，保留原文件')
        if target.exists():
            if target.is_symlink() or digest(target)!=expected:raise ValueError('文献库目标名称冲突，不覆盖')
        else:
            os.link(staging,target);published=True
        sync_directory(library)
        if digest(holding)!=expected:raise ValueError('转移期间源文件变化，保留原文件')
        holding.unlink();holding=None;committed=True
        sync_directory(source.parent)
        return str(target)
    except BaseException:
        if published and not committed:target.unlink(missing_ok=True)
        if holding is not None and os.path.lexists(holding):
            try:
                os.link(holding,source,follow_symlinks=False)
            except FileExistsError:
                raise RuntimeError(f'源路径已被占用；原字节保留于 {holding}')
            else:holding.unlink()
        raise
    finally:staging.unlink(missing_ok=True)
