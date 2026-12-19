import threading
import time
import logging
import os
import ephem
from dotenv import load_dotenv
import global_vars

load_dotenv('/home/pi/home_display/.env')

logger = logging.getLogger('home_display.sun_moon')


class SunMoon(threading.Thread):
    def __init__(self):
        threading.Thread.__init__(self, daemon=True)
        self.home = ephem.Observer()
        # ephem parses strings as degrees ("36.388" or "36:23.3")
        self.home.lat = os.getenv('LATITUDE', '36:23.3')
        self.home.lon = os.getenv('LONGITUDE', '127:19.6')
        self.home.elev = float(os.getenv('ELEVATION', '90'))
        self.val = {'sun_next_rise_datetime': 0, 'sun_next_set_datetime': 0,
                    'moon_next_rise_datetime': 0, 'moon_next_set_datetime': 0, 'moon_phase': 0.0,
                    'is_valid': False}
        self.interval = 3600

    def run(self):
        while global_vars.is_thread_continued:
            ok = self.update_sun_moon_info(self)
            if ok:
                global_vars.sunrise_datetime = self.val["sun_next_rise_datetime"]
                global_vars.sunset_datetime = self.val["sun_next_set_datetime"]
                logger.info('Next sunrise %s, next sunset %s',
                            global_vars.sunrise_datetime.strftime('%m/%d %H:%M'),
                            global_vars.sunset_datetime.strftime('%m/%d %H:%M'))
            end = time.time() + (self.interval if ok else 60)
            while global_vars.is_thread_continued and time.time() < end:
                time.sleep(1.0)

    @staticmethod
    def update_sun_moon_info(param):
        try:
            sun = ephem.Sun()
            moon = ephem.Moon()
            # ephem works in UTC: ephem.now() is correct, datetime.now() (local) is 9 h off
            param.home.date = ephem.now()

            param.val['sun_next_rise_datetime'] = ephem.localtime(param.home.next_rising(sun))
            param.val['sun_next_set_datetime'] = ephem.localtime(param.home.next_setting(sun))
            param.val['moon_next_rise_datetime'] = ephem.localtime(param.home.next_rising(moon))
            param.val['moon_next_set_datetime'] = ephem.localtime(param.home.next_setting(moon))

            moon.compute(param.home.date)
            param.val['moon_phase'] = moon.phase  # percent illuminated

            param.val['is_valid'] = True
            return True

        except Exception as e:
            logger.error('Failed to compute sun/moon times: %s', e)
            return False
