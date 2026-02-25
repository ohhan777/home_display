#!/bin/bash
# Home Display Startup Script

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
python3 home_display.py

echo "Home Display started"
