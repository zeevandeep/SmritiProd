#!/bin/bash

# Setup script for weekly insights cron job
# Adds a cron job to run every Sunday at 12 PM GMT

echo "Setting up weekly insights cron job..."

# Get the absolute path to the script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CRON_SCRIPT="$SCRIPT_DIR/weekly_insights_cron.sh"

# Cron job entry: every Sunday at 12 PM GMT
# Format: minute hour day_of_month month day_of_week command
CRON_ENTRY="0 12 * * 0 $CRON_SCRIPT"

# Check if cron job already exists
if crontab -l 2>/dev/null | grep -q "$CRON_SCRIPT"; then
    echo "Weekly insights cron job already exists"
else
    # Add the cron job
    echo "Adding weekly insights cron job..."
    (crontab -l 2>/dev/null; echo "$CRON_ENTRY") | crontab -
    
    if [ $? -eq 0 ]; then
        echo "✅ Weekly insights cron job added successfully!"
        echo "Schedule: Every Sunday at 12:00 PM GMT"
        echo "Script: $CRON_SCRIPT"
        echo "Log file: /tmp/weekly_insights_cron.log"
    else
        echo "❌ Failed to add cron job"
        exit 1
    fi
fi

echo ""
echo "Current cron jobs:"
crontab -l 2>/dev/null || echo "No cron jobs found"

echo ""
echo "To view cron logs: tail -f /tmp/weekly_insights_cron.log"
echo "To manually test: $CRON_SCRIPT"