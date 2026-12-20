#!/bin/bash
echo "Installing dependencies..."
pip3 install -r requirements.txt --break-system-packages 2>/dev/null || pip3 install -r requirements.txt
echo "Starting CampusNotes on http://localhost:5000"
python3 app.py
