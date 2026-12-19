from tkinter import *
import time
from gui_clocks.clocks import *
import global_vars
import os
import subprocess
import logging
from dotenv import load_dotenv

load_dotenv('/home/pi/home_display/.env')

logger = logging.getLogger('home_display.gui')


def _env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


# Screen schedule (hours) and motion timeouts, from .env (defaults = previous hard-coded values)
WEEKDAY_MORNING = (_env_int('SCREEN_ON_TIME_WEEKDAY_MORNING_START', 6), _env_int('SCREEN_ON_TIME_WEEKDAY_MORNING_END', 10))
WEEKDAY_EVENING = (_env_int('SCREEN_ON_TIME_WEEKDAY_EVENING_START', 16), _env_int('SCREEN_ON_TIME_WEEKDAY_EVENING_END', 24))
WEEKEND = (_env_int('SCREEN_ON_TIME_WEEKEND_START', 6), _env_int('SCREEN_ON_TIME_WEEKEND_END', 24))
MOTION_TIMEOUT_WORKING = _env_int('MOTION_TIMEOUT_WORKING_HOURS', 900)
MOTION_TIMEOUT_OTHER = _env_int('MOTION_TIMEOUT_OTHER_HOURS', 600)
# If SmartThings has not answered for this long, keep the screen on (fail-safe)
SENSOR_STALE_SECONDS = 900

BRIGHTNESS_PATH = '/sys/class/backlight/rpi_backlight/brightness'
BRIGHTNESS_ON = 255
BRIGHTNESS_OFF = 50  # Dim but keeps touch controller alive


def set_display_power(on: bool) -> bool:
    """
    Control display brightness instead of power on/off.
    Keeps touch input always alive by never fully powering off the display.
    Returns True if successful, False otherwise
    """
    value = str(BRIGHTNESS_ON if on else BRIGHTNESS_OFF)
    try:
        with open(BRIGHTNESS_PATH, 'w') as f:
            f.write(value)
        logger.info(f'Display {"ON" if on else "OFF"} (brightness={value})')
        return True
    except PermissionError:
        try:
            result = subprocess.run(
                f'echo {value} | sudo tee {BRIGHTNESS_PATH}',
                shell=True, capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                logger.info(f'Display {"ON" if on else "OFF"} (brightness={value}, via sudo)')
                return True
            else:
                logger.error(f'Failed to set brightness: {result.stderr}')
                return False
        except Exception as e:
            logger.error(f'Error setting brightness via sudo: {e}')
            return False
    except Exception as e:
        logger.error(f'Error setting brightness: {e}')
        return False


class GuiMain(Tk):
    w = 0
    h = 0
    curr_tm = time.localtime(time.time())
    last_display_check = 0
    display_check_interval = 1.0
    last_touch_time = 0.0
    sensor_stale = False

    def __init__(self, *args, **kwargs):
        Tk.__init__(self, *args, **kwargs)
        self.attributes('-fullscreen', True)
        self.title("Home Display App")
        self.start_time = time.time()
        self.w, self.h = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry("%dx%d+0+0" % (self.w, self.h))
        self.focus_set()
        self.bind('<Escape>', lambda e: self.Destroy(self))

        container = Frame(self)
        container.pack(side="top", fill="both", expand=True)
        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure(0, weight=1)

        # Initialize screen as ON
        global_vars.screen_on = True
        set_display_power(True)
        logger.info('GUI initialized, display turned on')

        self.frames = {}
        for F in (OrigClock, NeoClock, RainClock, GraphicClock):
            page_name = F.__name__
            frame = F(parent=container, controller=self)
            self.frames[page_name] = frame
            frame.grid(row=0, column=0, sticky="nsew")

        # Black screen overlay for "off" state (touch still works)
        self.blank_frame = Frame(container, bg='black')
        self.blank_frame.grid(row=0, column=0, sticky="nsew")
        self.blank_frame.bind("<Button-1>", lambda e: self._on_touch_wake(e))

        # Show clock initially
        self.ShowFrame("GraphicClock")

    def _on_touch_wake(self, event):
        """Handle touch on blank screen to wake display"""
        logger.info(f'Touch on blank screen at ({event.x}, {event.y})')
        # count the touch as activity, otherwise the next check turns the screen off again
        self.last_touch_time = time.time()
        if not global_vars.screen_on:
            if set_display_power(True):
                global_vars.screen_on = True
                self.ShowFrame("GraphicClock")
                logger.info('Display woken up by touch')

    def ShowFrame(self, page_name):
        frame = self.frames[page_name]
        frame.tkraise()

    def UpdateFrame(self, page_name):
        frame = self.frames[page_name]
        frame.Update()

    def Go(self):
        self.Update()
        self.mainloop()

    def Update(self):
        try:
            self.curr_tm = time.localtime(time.time())
            current_time = time.time()

            if current_time - self.last_display_check >= self.display_check_interval:
                self.last_display_check = current_time
                self.check_display_state()

            # Update clock data always (even when screen off)
            self.UpdateFrame('GraphicClock')
        except Exception:
            # never let one bad tick stop the clock: the next one is scheduled below
            logger.exception('Error during screen update')
        finally:
            curr_t = time.time()
            delay = (1 - curr_t + int(curr_t)) * 1000
            self.after(int(delay) + 1, self.Update)

    def check_display_state(self):
        now = time.time()
        delta_seconds = MOTION_TIMEOUT_WORKING if self.is_working_hour() else MOTION_TIMEOUT_OTHER
        st = global_vars.smartthings_val

        # A short SmartThings outage keeps the current state (last_motion_time is kept).
        # Only if the sensor has been silent for a long time, fail safe and keep the screen on.
        last_ok = max(st.get('last_update_time', 0) or 0, self.start_time)
        stale = now - last_ok > SENSOR_STALE_SECONDS
        if stale != self.sensor_stale:
            self.sensor_stale = stale
            if stale:
                logger.warning('No SmartThings data for %d min, keeping display on', SENSOR_STALE_SECONDS // 60)
            else:
                logger.info('SmartThings data available again')

        last_activity = max(st.get('last_motion_time', 0) or 0, self.last_touch_time)
        time_since_motion = now - last_activity if last_activity else 0
        should_be_off = not stale and time_since_motion > delta_seconds

        # Turn off: dim backlight + show black screen
        if global_vars.screen_on and should_be_off:
            logger.info(f'Turning display OFF (no motion for {time_since_motion:.0f}s)')
            if set_display_power(False):
                global_vars.screen_on = False
                self.blank_frame.tkraise()

        # Turn on: restore brightness + show clock
        elif not global_vars.screen_on and not should_be_off:
            logger.info(f'Turning display ON (motion detected {time_since_motion:.0f}s ago)')
            if set_display_power(True):
                global_vars.screen_on = True
                self.ShowFrame("GraphicClock")

    def is_working_hour(self) -> bool:
        h = self.curr_tm.tm_hour
        if self.curr_tm.tm_wday < 5:
            # morning end is inclusive (6..10 means until 10:59), as before
            return (WEEKDAY_MORNING[0] <= h <= WEEKDAY_MORNING[1]
                    or WEEKDAY_EVENING[0] <= h < WEEKDAY_EVENING[1])
        return WEEKEND[0] <= h < WEEKEND[1]

    @staticmethod
    def Destroy(self):
        logger.info('Application terminating...')
        global_vars.is_thread_continued = False
        self.destroy()
