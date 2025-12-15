#!/bin/bash
# Start script for Render deployment

# Set default port if not provided
PORT=${PORT:-10000}

# Run Streamlit
streamlit run app.py \
    --server.port $PORT \
    --server.address 0.0.0.0 \
    --server.headless true \
    --browser.gatherUsageStats false

