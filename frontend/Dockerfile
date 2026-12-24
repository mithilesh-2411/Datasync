# DataSync Enterprise — Frontend & Nginx Reverse Proxy Image
FROM nginx:1.27-alpine

# Remove default site configuration.
RUN rm -f /etc/nginx/conf.d/default.conf

# Copy hardened Nginx configuration, reusable header snippet, and static frontend assets.
COPY deploy/nginx/nginx.conf /etc/nginx/nginx.conf
COPY deploy/nginx/security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY deploy/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY frontend/login.html frontend/register.html frontend/index.html /usr/share/nginx/html/
COPY frontend/assets /usr/share/nginx/html/assets

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -qO- http://127.0.0.1/health >/dev/null 2>&1 || exit 1

CMD ["nginx", "-g", "daemon off;"]
