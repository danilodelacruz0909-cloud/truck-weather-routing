# Build the React app
FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Serve the API and the built app with Django
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 DJANGO_DEBUG=0 FRONTEND_DIST=/app/frontend/dist
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=frontend /app/frontend/dist /app/frontend/dist
# Pre-compress the static files so WhiteNoise can serve gzip versions.
RUN python -m whitenoise.compress /app/frontend/dist
EXPOSE 8000
# One worker with threads: the in-memory cache is then shared by all requests,
# so the heatmap request reuses the routes the plan request has just fetched.
CMD ["sh", "-c", "gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 8 --timeout 120"]
