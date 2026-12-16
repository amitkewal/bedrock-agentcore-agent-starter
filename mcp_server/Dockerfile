FROM public.ecr.aws/docker/library/python:3.13-slim
RUN useradd --uid 10001 app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py .
USER 10001
EXPOSE 8000
CMD ["python", "server.py"]
