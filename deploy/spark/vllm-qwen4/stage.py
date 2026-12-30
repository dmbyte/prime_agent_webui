"""Stage only the reviewed upstream files. No in-place replacement."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import urllib.request

REVISION = '96ea0a8503cae69ab63ba4710bce595e50d2998e'
IMAGE = 'vllm/vllm-openai@sha256:d835af2c76ac370346ada7d8e8e61152fbf0a401b03f7732be3039fb49951d67'
REPO = 'Qwen/Qwen4-35B-A3B-FP8'
MANIFEST = '59980981404f0d895fc589241b306c1439bb082791125885a07ac005a23b892b'
MODEL = Path.home() / 'models/qwen4-fp8-96ea0a850'
CACHE = Path.home() / '.cache/qwen4-fp8-96ea0a850'


def validate(files):
    items = sorted((r['rfilename'], r['size'], r.get('lfs', {}).get('sha256', r['blobId'])) for r in files)
    if hashlib.sha256(json.dumps(items, separators=(',', ':')).encode()).hexdigest() != MANIFEST:
        raise ValueError('Unexpected Qwen4 artifact list')
    return items


def verify(folder, files, full):
    items = validate(files)
    allowed = {name for name, _, _ in items} | {'prime-stage-receipt.json'}
    for path in folder.rglob('*'):
        if path.is_symlink() or (not path.is_dir() and str(path.relative_to(folder)) not in allowed):
            raise ValueError('Unexpected model artifact: ' + path.name)
    for name, size, digest in items:
        path = folder / name
        if not path.is_file() or path.resolve() != path or path.stat().st_size != size:
            raise ValueError('Invalid file: ' + name)
        if full or size < 100_000_000:
            h = hashlib.sha256() if len(digest) == 64 else hashlib.sha1(('blob %d\0' % size).encode())
            with path.open('rb') as source:
                for data in iter(lambda: source.read(8 << 20), b''):
                    h.update(data)
            if h.hexdigest() != digest:
                raise ValueError('Hash mismatch: ' + name)


def stage(source=None):
    if MODEL.exists():
        raise FileExistsError(MODEL)
    if source:
        files = json.loads((source/'prime-stage-receipt.json').read_text())['files']
    else:
        url = 'https://huggingface.co/api/models/' + REPO + '/revision/' + REVISION + '?blobs=true'
        with urllib.request.urlopen(url, timeout=60) as response:
            files = json.load(response)['siblings']
    items = validate(files)
    temp = MODEL.with_suffix('.staging')
    temp.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, size, _ in items:
        path = temp/name
        path.parent.mkdir(exist_ok=True, mode=0o700)
        if path.is_symlink() or path.resolve() != path:
            raise ValueError('Unexpected staging path')
        if source:
            subprocess.run(['cp', '--reflink=auto', str(source/name), str(path)], check=True)
        elif not path.exists() or path.stat().st_size != size:
            url = 'https://huggingface.co/' + REPO + '/resolve/' + REVISION + '/' + name
            subprocess.run(['curl', '-fsSL', '--retry', '3', '-C', '-', '-o', str(path), url], check=True)
    verify(temp, files, full=True)
    (temp/'prime-stage-receipt.json').write_text(json.dumps(dict(revision=REVISION, image=IMAGE, files=files)))
    temp.rename(MODEL)
    print('Verified and staged', len(items), 'files')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path)
    stage(parser.parse_args().source)
