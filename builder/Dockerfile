FROM docker:27-cli

# 构建日志、镜像检查都靠 docker CLI；Python 只用来跑本服务（stdlib，无第三方依赖）。
RUN apk add --no-cache python3

WORKDIR /app
COPY server.py /app/server.py

EXPOSE 8200
CMD ["python3", "/app/server.py"]
