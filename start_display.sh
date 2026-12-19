#!/bin/bash
# Home Display Startup Script

# Prevent duplicate execution (atomic lock, held until python exits)
exec 9>/tmp/home_display.lock
if ! flock -n 9; then
    echo "home_display is already running. Exiting."
    exit 0
fi

# Wait for X server to be ready
sleep 5

# Disable DPMS and screen blanking
export DISPLAY=:0
xset -dpms
xset s off
xset s noblank

echo "DPMS and screen blanking disabled"

# Allow pi user to control backlight brightness (keeps touch alive)
sudo chmod 666 /sys/class/backlight/rpi_backlight/brightness
sudo chmod 666 /sys/class/backlight/rpi_backlight/bl_power
echo "Backlight control permissions set"

# Start the home display application
cd /home/pi/home_display
exec python3 home_display.py
