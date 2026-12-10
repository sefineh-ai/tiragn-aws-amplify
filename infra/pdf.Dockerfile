# PDF report worker (SRS 6.8): WeasyPrint needs Pango, so this Lambda is a container image.
# Python packages are prepared by scripts/build-lambda.sh; this image only adds Pango and fonts.
# Pinned by digest so every build is identical and reuses the cached base (update deliberately).
FROM public.ecr.aws/lambda/python:3.12@sha256:a02e8fe47c7794cb2702ca10a9ae83fd35ce0a3e26b293249bd8ee9d33468738
# Noto Sans Ethiopic: DejaVu Sans has no Amharic letters, so an Amharic name would print as boxes.
RUN dnf install -y pango dejavu-sans-fonts google-noto-sans-ethiopic-fonts && dnf clean all
COPY task/ ${LAMBDA_TASK_ROOT}/
CMD ["jobs.pdf.handler"]
