#!/bin/bash
# ─────────────────────────────────────────────
#  Jackson Content Pipeline — Start Script
#  Double-click this file to launch the app
# ─────────────────────────────────────────────

# Navigate to the script's directory
cd "$(dirname "$0")"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Jackson Content Pipeline"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Check for .env file
if [ ! -f ".env" ]; then
    echo ""
    echo "⚠️  First time setup detected."
    echo "   Please copy .env.example to .env and fill in your API keys."
    echo "   Then double-click start.command again."
    echo ""
    cp .env.example .env
    open .env
    read -p "Press Enter after you've filled in your API keys..."
fi

# Check for Python
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 not found. Please install it from https://python.org"
    read -p "Press Enter to exit..."
    exit 1
fi

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo ""
    echo "📦 First run — installing dependencies (one-time, takes ~30 seconds)..."
    python3 -m venv venv
    source venv/bin/activate
    pip install -q -r requirements.txt
    echo "✅ Dependencies installed."
else
    source venv/bin/activate
fi

echo ""
echo "🚀 Starting Jackson Pipeline..."
echo "   Opening in your browser at http://localhost:5001"
echo ""
echo "   (Keep this window open while using the app)"
echo "   (Press Ctrl+C to stop)"
echo ""

# Open browser after a short delay
(sleep 1.5 && open http://localhost:5001) &

# Start the Flask app
python3 app.py
