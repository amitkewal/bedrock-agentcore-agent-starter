# ARM64 is the AgentCore default: docker buildx build --platform linux/arm64 agent
FROM public.ecr.aws/amazonlinux/amazonlinux:2023

# Snapshot-safe OpenSSL: Runtime V2 restores every session from one snapshot,
# and ordinary OpenSSL could repeat "random" values across sessions.
RUN dnf swap -y openssl-libs openssl-snapsafe-libs \
 && dnf install -y python3.13 python3.13-pip shadow-utils \
 && dnf clean all \
 && useradd --uid 10001 --create-home agent

WORKDIR /app
COPY requirements.txt .
RUN python3.13 -m pip install --no-cache-dir -r requirements.txt
COPY . .

USER 10001
EXPOSE 8080
# opentelemetry-instrument sends traces to CloudWatch GenAI Observability
CMD ["opentelemetry-instrument", "python3.13", "app.py"]
