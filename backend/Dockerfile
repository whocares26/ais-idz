FROM python:3.12-slim
WORKDIR /project
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/project/backend:/project OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MPLBACKEND=Agg
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY simulator simulator
COPY scripts scripts

RUN chmod -R a+rX backend simulator scripts
