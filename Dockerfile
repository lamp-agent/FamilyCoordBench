FROM python:3.12-alpine@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
WORKDIR /opt/familycoordbench
COPY LICENSE LICENSE-DATA LICENSING.md ./
COPY familycoordbench/ familycoordbench/
COPY fcb/ fcb/
USER 65534:65534
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
ENTRYPOINT ["python", "-B", "-m", "familycoordbench.world"]
CMD ["run", "--days", "7", "--language", "en", "--out", "/tmp/week"]
