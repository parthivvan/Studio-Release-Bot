FROM python:3.12-slim

WORKDIR /app

COPY bot.py channels.json ./

CMD ["python", "-u", "bot.py", "--interval", "15"]
