"""Refresh only known earlier Prime-owned policies while tasks are idle."""
import argparse
import hashlib
import os
from pathlib import Path
import stat
import tempfile

PREVIOUS = {
    '4ec18b675bb3907b62801dc7714a5aa5308c38ca4598831ba0c23708ed0cc268',
    '8561b123cca05d767ff59f2a7bef62a06e623b2e97f39623bda81e1e4eee3bc2',
}


def refresh(root, template, apply=False):
    if b'spark-qwen/qwen4-fp8' not in template or root.resolve() != root:
        raise ValueError('Use an absolute workspace root and the Qwen4 managed policy')
    heading = b'## Model routing\n'
    end = b'## Safety boundaries\n'
    if template.count(heading) != 1 or template.count(end) != 1:
        raise ValueError('Missing policy headings')
    routing = template.split(heading)[1].split(end)[0]
    counts = dict(eligible=0, refreshed=0, current=0, skipped=0)
    for folder in root.iterdir():
        path = folder / 'AGENTS.md'
        if folder.is_symlink() or not folder.is_dir() or path.is_symlink() or not path.is_file():
            continue
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 16384
                or info.st_uid != os.geteuid()):
            counts['skipped'] += 1
            continue
        original = path.read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        if heading + routing + end in original:
            counts['current'] += 1
            continue
        if digest not in PREVIOUS:
            counts['skipped'] += 1
            continue
        counts['eligible'] += 1
        if not apply:
            continue
        backup = folder / ('AGENTS.md.pre-qwen4-' + digest[:12])
        if not backup.exists():
            with backup.open('xb') as f:
                os.fchmod(f.fileno(), 0o600)
                f.write(original)
        if backup.is_symlink() or backup.read_bytes() != original:
            raise RuntimeError('Backup conflict')
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
            temp = Path(f.name)
            f.write(original.split(heading)[0] + heading + routing + end + original.split(end)[1])
            os.fchmod(f.fileno(), stat.S_IMODE(info.st_mode) & 0o640)
        try:
            if path.is_symlink() or path.read_bytes() != original:
                raise RuntimeError('Policy changed during migration')
            temp.replace(path)
            counts['refreshed'] += 1
        finally:
            temp.unlink(missing_ok=True)
    return counts


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace_root', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    policy = Path('/usr/local/lib/prime-runner/AGENTS.managed.md')
    print(refresh(args.workspace_root, policy.read_bytes(), args.apply))
