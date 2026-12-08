# On-demand PyMC job. Not part of `tempus up`; run with `tempus batch`.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HOME=/tmp
# PyTensor compiles C; without a compiler it falls back to a much slower Python mode.
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY jobs ./jobs
CMD ["python", "-m", "jobs.duration_calibration"]
