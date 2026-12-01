#!/usr/bin/env python3
"""Bounded CUDA transfer/memory correctness probe; no clocks/ECC/firmware changes."""

import ctypes as C
import json, subprocess, time


def main():
    lib = C.CDLL("/usr/local/cuda/lib64/libcudart.so")
    lib.cudaGetErrorString.restype = C.c_char_p

    def call(name, *args):
        code = getattr(lib, name)(*args)
        if code:
            raise RuntimeError(name + ": " + lib.cudaGetErrorString(code).decode())

    host = C.c_void_p()
    first = C.c_void_p()
    second = C.c_void_p()
    size = 64 * 1024 * 1024
    call("cudaMallocHost", C.byref(host), C.c_size_t(size))
    try:
        call("cudaMalloc", C.byref(first), C.c_size_t(size))
        call("cudaMalloc", C.byref(second), C.c_size_t(size))
        C.memset(host, 0x5A, size)
        call("cudaMemcpy", first, host, C.c_size_t(size), 1)
        rows = []
        for name, dest, source, kind, repeats in [
            ("host_to_gpu", first, host, 1, 100),
            ("gpu_to_host", host, first, 2, 100),
            ("gpu_to_gpu", second, first, 3, 1000),
        ]:
            start = time.perf_counter()
            for _ in range(repeats):
                call("cudaMemcpy", dest, source, C.c_size_t(size), kind)
            call("cudaDeviceSynchronize")
            seconds = time.perf_counter() - start
            status = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=pcie.link.gen.current,pcie.link.width.current,power.draw,temperature.gpu",
                    "--format=csv,noheader",
                ],
                text=True,
            ).strip()
            rows.append(
                {
                    "operation": name,
                    "payload_bytes": size * repeats,
                    "seconds": seconds,
                    "payload_GB_per_second": size * repeats / seconds / 1e9,
                    "gpu_link_power_temperature": status,
                }
            )
        C.memset(host, 0, size)
        call("cudaMemcpy", host, second, C.c_size_t(size), 2)
        data = C.string_at(host, size)
        assert data.count(b"Z") == size, "Device copy corruption"
        print(
            json.dumps(
                {
                    "probe": "cuda-transfer-v1",
                    "correct": True,
                    "buffer_bytes": size,
                    "results": rows,
                },
                indent=2,
            )
        )
    finally:
        if second.value:
            call("cudaFree", second)
        if first.value:
            call("cudaFree", first)
        call("cudaFreeHost", host)


if __name__ == "__main__":
    main()
