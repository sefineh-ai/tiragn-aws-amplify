#!/usr/bin/env bash
# Builds the Python Lambda bundle (API, jobs, WebSocket) for arm64 / Python 3.12 into infra/build/lambda.
# Wheels are downloaded for the Lambda platform, so no Docker is needed.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
backend="$here/../backend"
out="$here/build/lambda"
rm -rf "$out" && mkdir -p "$out"
cd "$backend"
uv export --frozen --no-dev --no-hashes --no-emit-project --format requirements-txt > "$here/build/requirements.txt"
uv pip install --quiet --target "$out" --python-version 3.12 --python-platform aarch64-manylinux_2_28 \
  --only-binary :all: -r "$here/build/requirements.txt"
cp -r app jobs dicomweb_proxy "$out/"
# DICOMweb proxy: uvicorn behind the Lambda Web Adapter layer, started by run.sh.
uv pip install --quiet --target "$out" --python-version 3.12 --python-platform aarch64-manylinux_2_28 \
  --only-binary :all: "uvicorn>=0.32"
printf '#!/bin/bash\nexec python3 -m uvicorn dicomweb_proxy.app:app --host 127.0.0.1 --port "${PORT:-8080}" --log-level warning\n' > "$out/run.sh"
chmod +x "$out/run.sh"
# boto3/botocore ship in the Lambda runtime too, but we pin ours (the signin client is recent).
find "$out" -name "__pycache__" -type d -prune -exec rm -rf {} +
find "$out" -name "*.dist-info" -path "*/tests/*" -prune -exec rm -rf {} + 2>/dev/null || true
du -sh "$out"

# PDF worker: a container image (WeasyPrint needs Pango). Its Python packages are downloaded here, for
# x86_64, so the image build itself only installs Pango and copies files.
pdf="$here/build/pdf-image"
rm -rf "$pdf" && mkdir -p "$pdf/task"
uv export --frozen --no-dev --no-hashes --no-emit-project --extra pdf --format requirements-txt > "$here/build/requirements-pdf.txt"
uv pip install --quiet --target "$pdf/task" --python-version 3.12 --python-platform x86_64-manylinux_2_28 \
  --only-binary :all: -r "$here/build/requirements-pdf.txt"
cp -r app jobs "$pdf/task/"
find "$pdf/task" -name "__pycache__" -type d -prune -exec rm -rf {} +
cp "$here/pdf.Dockerfile" "$pdf/Dockerfile"
du -sh "$pdf"
