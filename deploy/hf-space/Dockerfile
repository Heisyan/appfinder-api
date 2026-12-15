# Hugging Face Space (Docker SDK). The Space repo holds only this file and
# README.md; the code comes from GitHub, so a "Factory rebuild" deploys main.
FROM python:3.12-slim

RUN useradd -m -u 1000 user
WORKDIR /home/user/app

# A remote ADD is re-fetched on every build, so a rebuild picks up new commits.
ADD https://github.com/Heisyan/appfinder-api/archive/refs/heads/main.tar.gz /tmp/src.tar.gz
RUN tar -xzf /tmp/src.tar.gz --strip-components=1 \
    && rm /tmp/src.tar.gz \
    && pip install --no-cache-dir -r requirements.txt \
    && python -m app.build_index \
    && chown -R user:user /home/user/app

USER user
ENV PYTHONUNBUFFERED=1
EXPOSE 7860
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
