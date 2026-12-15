# ── Stage 1: Python Backend ─────────────────────────────────────────────────────
FROM python:3.12-slim AS backend

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source code
COPY backend/model/ ./model/
COPY backend/api/ ./api/
COPY backend/dataset/ ./dataset/

# Generate data and preprocess (if weights not present)
RUN cd model && python dataset/../dataset/bus_data_simulator.py || true
RUN cd model && python preprocess.py || true
RUN cd model && python train.py || true

EXPOSE 5000

# Run the Flask API server
CMD ["python", "api/app.py"]


# ── Stage 2: Frontend Build ────────────────────────────────────────────────────
FROM node:20-alpine AS frontend-builder

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ .
RUN npm run build


# ── Stage 3: Serve Frontend ────────────────────────────────────────────────────
FROM nginx:alpine AS frontend

COPY --from=frontend-builder /app/dist /usr/share/nginx/html

# Nginx config: serve frontend, proxy API to backend
RUN echo 'server { \
    listen 80; \
    location / { \
        root /usr/share/nginx/html; \
        index index.html; \
        try_files $uri $uri/ /index.html; \
    } \
    location /api/ { \
        proxy_pass http://backend:5000/; \
        proxy_http_version 1.1; \
        proxy_set_header Upgrade $http_upgrade; \
        proxy_set_header Connection "upgrade"; \
        proxy_set_header Host $host; \
    } \
    location /socket.io/ { \
        proxy_pass http://backend:5000/socket.io/; \
        proxy_http_version 1.1; \
        proxy_set_header Upgrade $http_upgrade; \
        proxy_set_header Connection "upgrade"; \
        proxy_set_header Host $host; \
    } \
}' > /etc/nginx/conf.d/default.conf

EXPOSE 80
