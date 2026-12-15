#!/bin/bash
# Quick start script for the Bus Tracker backend
# Run from the project root: bash start.sh

cd "$(dirname "$0")/backend"

echo "========================================="
echo "  Private Bus Tracker - Backend Server"
echo "========================================="

# Remove old databases for fresh start
rm -f gps_tracking.db predictions.db

# Activate venv
source venv/bin/activate

# Start server
echo ""
echo "Starting server on http://127.0.0.1:5001"
echo "Press Ctrl+C to stop"
echo ""

python api/app.py
