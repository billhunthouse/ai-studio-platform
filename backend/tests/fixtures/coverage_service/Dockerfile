FROM python:3.12-slim
RUN pip install --no-cache-dir coverage==7.6.10
WORKDIR /app
COPY app.py /app/app.py
CMD ["python", "app.py"]
