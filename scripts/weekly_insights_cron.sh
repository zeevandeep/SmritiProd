#!/bin/bash

# Weekly Insights Cron Job Script
# Runs every Sunday at 12 PM GMT to generate weekly insights for all eligible users

# Get the current date for logging
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S GMT')
LOG_FILE="/tmp/weekly_insights_cron.log"

echo "[$TIMESTAMP] Starting weekly insights batch generation..." >> "$LOG_FILE"

# Call the batch generation API endpoint
RESPONSE=$(curl -s -X POST "http://localhost:5000/api/v1/weekly-insights/batch-generate" \
    -H "Content-Type: application/json" \
    -w "HTTP_STATUS:%{http_code}")

# Extract HTTP status code
HTTP_STATUS=$(echo "$RESPONSE" | grep -o "HTTP_STATUS:[0-9]*" | cut -d: -f2)
RESPONSE_BODY=$(echo "$RESPONSE" | sed 's/HTTP_STATUS:[0-9]*$//')

if [ "$HTTP_STATUS" -eq 200 ]; then
    echo "[$TIMESTAMP] Weekly insights generation completed successfully" >> "$LOG_FILE"
    echo "[$TIMESTAMP] Response: $RESPONSE_BODY" >> "$LOG_FILE"
else
    echo "[$TIMESTAMP] Weekly insights generation failed with HTTP status: $HTTP_STATUS" >> "$LOG_FILE"
    echo "[$TIMESTAMP] Error response: $RESPONSE_BODY" >> "$LOG_FILE"
fi

echo "[$TIMESTAMP] Weekly insights cron job finished" >> "$LOG_FILE"
echo "----------------------------------------" >> "$LOG_FILE"