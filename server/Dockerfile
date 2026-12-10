FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# web_dist 由 npm run build 产出（见仓库根 README / compose 构建流程）
COPY app ./app
COPY web_dist ./web_dist

ENV TVFLASH_DATA=/data
VOLUME /data

EXPOSE 8080
# FORWARDED_ALLOW_IPS 由 compose 注入，禁止使用 *。
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers"]
