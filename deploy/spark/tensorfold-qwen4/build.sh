#!/usr/bin/env bash
# Build the reviewed native GB10 runtime without installing or starting a service.
set -euo pipefail
umask 077
test "$(uname -m)" = aarch64
out="$HOME/tensorfold-qwen4"
test ! -e "$out/image.id"
mkdir -p "$out/dflash2"
work=$(mktemp -d)
echo "Build directory $work"
git clone --no-checkout https://github.com/MiaAI-Lab/Qwen4-35B-FP8-DGX-Spark "$work/repo"
git -C "$work/repo" checkout --detach 9d5ad0d9143afea23876a37e557eddc2b4670fc4
cd "$work/repo/TensorFold"
curl -fLsS --retry 3 -o zig29.tar.xz https://ziglang.org/download/0.17.0/zig-aarch64-linux-0.17.0.tar.xz
echo '9e8d11661d4ae3bd57702a3832781e23ad151dde5798e16a5ccd503f65234ff8  zig29.tar.xz' | sha256sum -c -
sed -e '1a ENV CMAKE_BUILD_PARALLEL_LEVEL=3' \
    -e '/^RUN curl .*zig.tar.xz/c\COPY zig29.tar.xz /tmp/zig.tar.xz\nRUN echo "9e8d11661d4ae3bd57702a3832781e23ad151dde5798e16a5ccd503f65234ff8  /tmp/zig.tar.xz" | sha256sum -c - \&\& \\' \
    -e 's/zig build -Dnvcc/zig build -j2 -Dnvcc/' \
    -e 's/-j"$(nproc)"/-j2/' Dockerfile.source > Dockerfile.offline
docker build --iidfile "$work/id" -f Dockerfile.offline -t local/prime-tensorfold:9d5ad0d9 .
for file in config.json model.safetensors; do
  curl -fLsS --retry 3 -o "$out/dflash2/$file" "https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2/resolve/162f0a55c9d0649a91eaf7d4514df15f6c5c95c8/$file"
done
install -m600 "$work/id" "$out/image.id"
python3 "$out/start.py" --check --full
