#!/bin/bash
# Quick start script for the Bus Tracker frontend
# Run from the project root: bash start_frontend.sh

cd "$(dirname "$0")/frontend"

echo "========================================="
echo "  Private Bus Tracker - Frontend"
echo "========================================="
echo ""
echo "Frontend will open at http://localhost:5173"
echo "Make sure the backend is running first!"
echo ""

npm run dev
