#!/usr/bin/env python3
"""Synthetic local NVENC and CUDA speech checks; no account data or uploads."""

import argparse, json, re, subprocess, time
from pathlib import Path


def words(text):
    return re.findall(r"[a-z]+", text.lower())


def distance(a, b):
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(
                min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right))
            )
        previous = current
    return previous[-1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    rows = []

    def check(name, fn):
        start = time.monotonic()
        try:
            detail = fn()
            rows.append(
                {
                    "test": name,
                    "passed": True,
                    "seconds": time.monotonic() - start,
                    "details": detail,
                }
            )
        except Exception as e:
            rows.append(
                {
                    "test": name,
                    "passed": False,
                    "seconds": time.monotonic() - start,
                    "error": type(e).__name__ + ": " + str(e)[:400],
                }
            )
        (a.output / "media-results.json").write_text(json.dumps(rows, indent=2) + "\n")
        print(json.dumps(rows[-1]), flush=True)

    def video(codec):
        import imageio_ffmpeg

        binary = imageio_ffmpeg.get_ffmpeg_exe()
        target = a.output / (codec + ".mp4")
        command = [
            binary,
            "-y",
            "-hide_banner",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1920x1080:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000",
            "-t",
            "20",
            "-c:v",
            codec,
            "-preset",
            "p4",
            "-b:v",
            "6M",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(target),
        ]
        start = time.monotonic()
        r = subprocess.run(command, capture_output=True, text=True, timeout=120)
        elapsed = time.monotonic() - start
        (a.output / (codec + ".log")).write_text(r.stderr)
        if r.returncode:
            raise RuntimeError("Encoder failed; see local log")
        decoded = subprocess.run(
            [
                binary,
                "-hide_banner",
                "-i",
                str(target),
                "-map",
                "0:v:0",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        (a.output / (codec + "-decode.log")).write_text(decoded.stderr)
        frames = re.findall(r"frame=\s*(\d+)", decoded.stderr)
        assert decoded.returncode == 0 and frames and int(frames[-1]) == 600
        return {
            "encoder": codec,
            "frames": 600,
            "seconds": elapsed,
            "frames_per_second": 600 / elapsed,
            "bytes": target.stat().st_size,
            "decoded_all_frames": True,
        }

    def portrait():
        import imageio_ffmpeg

        binary = imageio_ffmpeg.get_ffmpeg_exe()
        target = a.output / "portrait-caption.mp4"
        font = subprocess.run(
            ["fc-match", "-f", "%{file}", "sans"],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
        if not Path(font).is_file() or any(c in font for c in "':\\"):
            raise RuntimeError("Unsupported font path")
        filters = (
            "crop=1080:1080,scale=720:720,pad=720:1280:0:280:color=black,drawtext=fontfile="
            + font
            + ":text='Synthetic caption test':fontsize=36:fontcolor=white:x=(w-tw)/2:y=1100"
        )
        command = [
            binary,
            "-hide_banner",
            "-y",
            "-ss",
            "3",
            "-i",
            str(a.output / "h264_nvenc.mp4"),
            "-t",
            "10",
            "-vf",
            filters,
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p4",
            "-c:a",
            "aac",
            str(target),
        ]
        start = time.monotonic()
        result = subprocess.run(command, capture_output=True, text=True, timeout=120)
        elapsed = time.monotonic() - start
        (a.output / "portrait-caption.log").write_text(result.stderr)
        if result.returncode:
            raise RuntimeError("Portrait caption encode failed; see local log")
        reader = imageio_ffmpeg.read_frames(str(target), pix_fmt="rgb24")
        metadata = next(reader)
        count = 0
        try:
            for frame in reader:
                count += 1
                if count == 1:
                    from PIL import Image

                    picture = Image.frombytes("RGB", metadata["size"], frame)
                    picture.save(a.output / "portrait-caption.png")
                    strip = picture.crop((0, 1080, 720, 1170))
                    assert max(strip.convert("L").getdata()) > 200, (
                        "caption missing from padded region"
                    )
        finally:
            reader.close()
        assert metadata["size"] == (720, 1280) and count == 300
        return {
            "size": [720, 1280],
            "decoded_frames": count,
            "trim_seconds": 10,
            "caption_pixels_verified": True,
            "encode_seconds": elapsed,
        }

    def speech(device):
        from huggingface_hub import snapshot_download
        from faster_whisper import WhisperModel
        import wave

        model = snapshot_download(
            "Systran/faster-whisper-small",
            revision="536b0662742c02347bc0e980a01041f333bce120",
            local_dir=str(a.output / "whisper-small"),
            token=False,
        )
        sentence = "The local assistant keeps private records on this computer. Please check the server console and create a printable mounting plate."
        source = a.output / "speech.wav"
        subprocess.run(
            ["espeak-ng", "-s", "140", "-w", str(source), sentence],
            check=True,
            timeout=30,
        )
        with wave.open(str(source)) as wav:
            duration = wav.getnframes() / wav.getframerate()
        start = time.monotonic()
        engine = WhisperModel(
            model,
            device=device,
            compute_type="float16" if device == "cuda" else "int8",
            cpu_threads=4,
            local_files_only=True,
        )
        load = time.monotonic() - start
        attempts = []
        for i in range(2):
            start = time.monotonic()
            segments, info = engine.transcribe(
                str(source), language="en", beam_size=5, vad_filter=False
            )
            transcript = " ".join(segment.text.strip() for segment in segments)
            elapsed = time.monotonic() - start
            wer = distance(words(sentence), words(transcript)) / len(words(sentence))
            attempts.append(
                {
                    "repeat": i,
                    "seconds": elapsed,
                    "audio_seconds": duration,
                    "real_time_factor": elapsed / duration,
                    "word_error_rate": wer,
                    "transcript": transcript,
                }
            )
        assert all(x["word_error_rate"] <= 0.15 for x in attempts)
        return {
            "model": "Systran/faster-whisper-small",
            "revision": "536b0662742c02347bc0e980a01041f333bce120",
            "device": device,
            "compute_type": "float16" if device == "cuda" else "int8",
            "load_seconds": load,
            "runs": attempts,
            "quality_scope": "one clean synthetic speech fixture only",
        }

    check("nvenc_h264", lambda: video("h264_nvenc"))
    check("nvenc_av1", lambda: video("av1_nvenc"))
    check("portrait_caption_trim", portrait)
    check("cuda_speech", lambda: speech("cuda"))
    check("cpu_speech", lambda: speech("cpu"))
    raise SystemExit(0 if all(row["passed"] for row in rows) else 1)


if __name__ == "__main__":
    main()
