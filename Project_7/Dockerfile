
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p app/generated \
    && python -m grpc_tools.protoc -I=proto \
       --python_out=app/generated \
       --grpc_python_out=app/generated \
       proto/catalog.proto \
    && sed -i 's/^import catalog_pb2 as/from app.generated import catalog_pb2 as/' \
       app/generated/catalog_pb2_grpc.py