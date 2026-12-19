import os
os.nice(17)
import logging
import global_vars  # sets up logging first
from info import weather, sun_moon, smartthings
import gui_main

# Only the data the clock shows is fetched: SmartThings (motion + indoor temp),
# KMA ultra-short-term observation (outdoor temp) and sun times (day/night background).
# info/air_dust.py and info/weather_forecast.py are kept but not started, since
# nothing on screen uses them.

if __name__ == '__main__':
    logger = logging.getLogger('home_display')
    logger.info('Home display starting')

    threads = [
        smartthings.Smartthings(),
        weather.Weather(),
        sun_moon.SunMoon(),
    ]
    for th in threads:
        th.start()  # daemon threads: they never keep the process alive on exit

    gui = gui_main.GuiMain()
    gui.Go()

    global_vars.is_thread_continued = False
    for th in threads:
        th.join(timeout=3)
    logger.info('Exit')
