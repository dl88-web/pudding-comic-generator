# 布丁漫畫生成器 API — 公開部署用
# 只用 Python 標準函式庫，不用裝套件
FROM python:3.12-slim
WORKDIR /app
COPY app.py characters.json ./
RUN mkdir -p comics
ENV PORT=8765
ENV PYTHONUNBUFFERED=1
EXPOSE 8765
CMD ["python3", "app.py"]
