FROM python:3.12-slim
WORKDIR /harness
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py experiment.py harness.py seed.py ./
COPY static ./static
COPY experiments ./experiments
ENV PORT=80 PYTHONUNBUFFERED=1
EXPOSE 80
CMD ["python", "harness.py"]
