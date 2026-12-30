"""Start the pinned single-slot Spark runtime, or validate the staging area."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request

from stage import CACHE, IMAGE, MODEL, REVISION, verify

NAME = 'vllm-qwen4'
ALIAS = 'qwen4-fp8'


def command():
    args = [
        '--pull=never', '--restart', 'unless-stopped', '-d', '--name', NAME,
        '--label', 'prime.inference=qwen4-fp8', '--label', 'prime.model-revision=' + REVISION,
        '--gpus', 'all', '--user', f'{os.getuid()}:{os.getgid()}', '--cap-drop=ALL',
        '--security-opt=no-new-privileges', '--memory=98g', '--memory-swap=98g',
        '--shm-size=8g', '-p', '127.0.0.1:30001:8000',
        '-v', str(MODEL) + ':/model:ro', '-v', str(CACHE) + ':/cache',
        '-e', 'HF_HUB_OFFLINE=1', '-e', 'TRANSFORMERS_OFFLINE=1',
        '-e', 'VLLM_NO_USAGE_STATS=1', '-e', 'HOME=/cache', '-e', 'MAX_JOBS=2',
        '-e', 'VLLM_USE_RUST_FRONTEND=1', IMAGE, '/model',
        '--served-model-name', ALIAS, '--trust-remote-code', '--enable-prefix-caching',
        '--max-model-len', '262144', '--disable-flashinfer-autotune',
        '--kv-cache-dtype', 'fp8', '--attention-config.indexer_kv_dtype', 'fp8',
        '--enable-auto-tool-choice', '--tool-call-parser', 'qwen4', '--reasoning-parser', 'qwen4',
        '--speculative-config', '{"method":"mtp","num_speculative_tokens":3,"index_share_for_mtp_iteration":true}',
        '--gpu-memory-utilization', '0.66', '--max-num-seqs', '1',
        '--max-num-batched-tokens', '8192', '--kv-cache-memory-bytes', '5905580032',
    ]
    fingerprint = hashlib.sha256(json.dumps(args).encode()).hexdigest()
    return ['run', '--label', 'prime.runtime-fingerprint=' + fingerprint, *args], fingerprint


def docker(*args):
    return subprocess.check_output(['docker', *args], timeout=90, text=True).strip()


def check_runtime(info, fingerprint, image):
    host = info['HostConfig']
    if (info['Config']['Labels'].get('prime.runtime-fingerprint') != fingerprint
            or info['Image'] != image or host['RestartPolicy']['Name'] != 'unless-stopped'
            or host['PortBindings'] != {'8000/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '30001'}]}
            or host['Memory'] != 98 << 30 or host['MemorySwap'] != 98 << 30):
        raise RuntimeError('Unexpected container configuration. Review before replacing it.')


def ready():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open('http://127.0.0.1:30001/v1/models', timeout=5) as response:
            rows = json.load(response)['data']
        return any(row['id'] == ALIAS and row['max_model_len'] == 262144 for row in rows)
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--full', action='store_true')
    args = parser.parse_args()
    receipt = json.loads((MODEL / 'prime-stage-receipt.json').read_text())
    if receipt['revision'] != REVISION or receipt['image'] != IMAGE:
        raise ValueError('Unexpected revision or image')
    verify(MODEL, receipt['files'], full=args.full)
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    image = json.loads(docker('image', 'inspect', IMAGE))[0]
    if image['Architecture'] != 'arm64':
        raise RuntimeError('Expected the Spark arm64 image')
    cmd, fingerprint = command()
    existing = NAME in docker('ps', '-a', '--format', '{{.Names}}').splitlines()
    if existing:
        info = json.loads(docker('inspect', NAME))[0]
        check_runtime(info, fingerprint, image['Id'])
    if args.check:
        print('Qwen4 preflight OK', fingerprint)
        return
    if {'llama-qwen38', 'vllm-qwen38', 'vllm-nemotron35'} & set(docker('ps', '--format', '{{.Names}}').splitlines()):
        raise RuntimeError('Stop competing model services first')
    if not existing:
        docker(*cmd)
    elif not info['State']['Running']:
        docker('start', NAME)
    try:
        deadline = time.monotonic() + 1800
        while time.monotonic() < deadline:
            info = json.loads(docker('inspect', NAME))[0]
            check_runtime(info, fingerprint, image['Id'])
            if not info['State']['Running'] or info['State']['Restarting']:
                raise RuntimeError('Engine startup failed')
            mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
            if int(mem['MemAvailable'].split()[0]) < 0.15 * int(mem['MemTotal'].split()[0]):
                raise RuntimeError('Below 15% available RAM')
            if ready():
                print('Qwen4 ready on loopback', flush=True)
                return
            time.sleep(3)
        raise TimeoutError('Qwen4 readiness timed out')
    except Exception:
        docker('stop', '--time=60', NAME)
        raise


if __name__ == '__main__':
    main()
