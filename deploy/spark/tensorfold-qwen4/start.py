"""TensorFold service. Preserve the independently staged vLLM rollback."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'vllm-qwen4'))
from stage import MODEL, REVISION, verify

NAME = 'tensorfold-qwen4'
ALIAS = 'qwen4-fp8'
SLOTS = 2
CONTEXT = 524288
VIEW = HERE / 'view'
DRAFT = HERE / 'dflash2'
CACHE = HERE / 'cache'
HASHES = {
    'config.json': '62812584d0cb5a1824a8141d7996cd546a97df952fe785a8e6e0c07e96a0801f',
    'model.safetensors': '50dd263ecee4e8e8ec26c1a7c3d3b9630450305483c35cad2f4b60cb7ad3dc9d',
}


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True).strip()


def image():
    import re
    digest = (HERE / 'image.id').read_text().strip()
    if not re.fullmatch('sha256:[0-9a-f]{64}', digest):
        raise ValueError('Pin the reviewed local TensorFold image first')
    if docker('image', 'inspect', '--format', '{{.Architecture}}', digest) != 'arm64':
        raise ValueError('Expected an arm64 Spark image')
    return digest


def prepare(full=False):
    manifest = json.loads((MODEL / 'prime-stage-receipt.json').read_text())
    if manifest['revision'] != REVISION:
        raise ValueError('Unexpected Qwen4 revision')
    verify(MODEL, manifest['files'], full=full)
    for name, expected in HASHES.items():
        p = DRAFT / name
        digest = hashlib.sha256()
        with p.open('rb') as f:
            for chunk in iter(lambda: f.read(8 << 20), b''):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ValueError('DFlash2 digest mismatch for ' + name)
    if set(x.name for x in DRAFT.iterdir()) != set(HASHES):
        raise ValueError('Unexpected drafter files')
    CACHE.mkdir(mode=0o700, exist_ok=True)
    VIEW.mkdir(mode=0o700, exist_ok=True)
    # Bind each shard over an empty mountpoint. No duplicate weights or writes
    # to the rollback model. Only copy tokenizer metadata from verified files.
    files = {x.name:x for x in MODEL.iterdir() if x.suffix in ('.json', '.txt', '.jinja', '.tiktoken', '.safetensors')
             and x.name != 'prime-stage-receipt.json'}
    files.update({x.name:x for x in (MODEL / 'tokenizer-compat').iterdir()})
    for p in VIEW.iterdir():
        if p.is_symlink() or not p.is_file() or p.name not in files:
            raise ValueError('Unexpected view entry')
    for name, src in files.items():
        dst = VIEW / name
        if name.endswith('.safetensors'):
            dst.touch()
        elif not dst.exists() or dst.read_bytes() != src.read_bytes():
            shutil.copyfile(src, dst)
    return image()


def command(digest):
    opts = ['docker', 'run', '--rm', '--pull=never', '--name', NAME,
            '--label', 'prime.inference=' + ALIAS, '--label', 'prime.model-revision=' + REVISION,
            '--gpus', 'all', '--user', f'{os.getuid()}:{os.getgid()}', '--cap-drop=ALL',
            '--security-opt=no-new-privileges', '--memory=98g', '--memory-swap=98g',
            '--shm-size=8g', '-p', '127.0.0.1:30001:8000', '--env-file', str(HERE/'runtime.env'),
            '-v', f'{CACHE}:/cache', '-v', f'{VIEW}:/model:ro', '-v', f'{DRAFT}:/dflash2:ro']
    for shard in sorted(MODEL.glob('*.safetensors')):
        opts.extend(['-v', f'{shard}:/model/{shard.name}:ro'])
    return opts + ['--entrypoint', 'tensorfold-native', digest, 'serve', '/model',
                   '--name', ALIAS, '--host', '0.0.0.0', '--port', '8000', '--context', str(CONTEXT),
                   '--kv-cache', 'fp8', '--parallel', str(SLOTS), '--max-tokens', '8192',
                   '--temperature', '0.6', '--top-p', '0.95', '--top-k', '20',
                   '--backend', 'cuda', '--prompt-cache-gib', '16', '--thinking',
                   '--vision', '--vision-max-images', '50', '--drafter', '/dflash2']


def ready():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(350):
        mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
        if int(mem['MemAvailable'].split()[0]) < 0.15 * int(mem['MemTotal'].split()[0]):
            raise RuntimeError('Below 15% available RAM')
        try:
            with opener.open('http://127.0.0.1:30001/v1/models', timeout=3) as r:
                rows = json.load(r)['data']
            with opener.open('http://127.0.0.1:30001/metrics', timeout=3) as r:
                lanes = [line.split() for line in r.read().decode().splitlines()
                         if line.startswith('tensorfold:lanes ')]
            if lanes and lanes != [['tensorfold:lanes', str(SLOTS)]]:
                raise RuntimeError(f'TensorFold did not provide {SLOTS} execution slots')
            if (any(row['id'] == ALIAS and row['max_model_len'] == CONTEXT for row in rows)
                    and lanes
                    and docker('inspect', '--format', '{{.State.Running}} {{.Image}}', NAME) == 'true ' + image()):
                print('TensorFold Qwen4 ready on loopback')
                return
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
            pass
        time.sleep(2)
    raise TimeoutError('TensorFold did not start')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('--ready', action='store_true')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--full', action='store_true')
    args = parser.parse_args()
    if args.ready:
        return ready()
    digest = prepare(args.full)
    if args.check:
        print('TensorFold stage verified', digest)
        return
    if {'vllm-qwen4','llama-qwen38','vllm-qwen38','vllm-nemotron35',NAME} & set(docker('ps','--format','{{.Names}}').splitlines()):
        raise RuntimeError('A model service is already active')
    os.execvp('docker', command(digest))


if __name__ == '__main__':
    main()
