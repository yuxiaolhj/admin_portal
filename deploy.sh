#!/bin/bash
set -e

cd /opt/admin_portal

# Pull latest code
git pull origin main

# Build and start containers
docker compose down
docker compose up -d --build

echo "Deployment complete!"