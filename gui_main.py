from tkinter import *
import time
from gui_clocks.clocks import *
import global_vars
import os
import subprocess
import logging

logger = logging.getLogger('home_display.gui')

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

    def __init__(self, *args, **kwargs):
        Tk.__init__(self, *args, **kwargs)
        self.attributes('-fullscreen', True)
        self.title("Home Display App")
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
        self.curr_tm = time.localtime(time.time())
        current_time = time.time()

        if current_time - self.last_display_check >= self.display_check_interval:
            self.last_display_check = current_time
            self.check_display_state()

        # Reset connection trials hourly
        if self.curr_tm.tm_min == 0 and self.curr_tm.tm_sec == 0:
            global_vars.weather_conn_trials = 0
            global_vars.weather_forecast_conn_trials = 0
            global_vars.ble_conn_trials = 0
            global_vars.air_dust_conn_trials = 0
            global_vars.living_idx_conn_trials = 0

        # Update clock data always (even when screen off)
        clock_name = 'GraphicClock'
        self.UpdateFrame(clock_name)

        # Only show clock if screen is on
        if global_vars.screen_on:
            self.ShowFrame(clock_name)

        curr_t = time.time()
        delay = (1 - curr_t + int(curr_t)) * 1000
        return self.after(int(delay) + 1, self.Update)

    def check_display_state(self):
        working_hour = self.is_working_hour()
        delta_seconds = 900 if working_hour else 600

        if not global_vars.smartthings_val.get('is_valid', False):
            logger.warning('SmartThings data not valid, keeping display on')
            if not global_vars.screen_on:
                if set_display_power(True):
                    global_vars.screen_on = True
                    self.ShowFrame("GraphicClock")
            return

        last_motion = global_vars.smartthings_val.get('last_motion_time', 0)

        if last_motion == 0 or last_motion is None:
            logger.warning('No valid last_motion_time, treating as recent motion')
            time_since_motion = 0
        else:
            time_since_motion = time.time() - last_motion

        should_be_off = time_since_motion > delta_seconds

        if int(time.time()) % 60 == 0:
            logger.info(f'Motion status: last={time_since_motion:.0f}s ago, '
                       f'threshold={delta_seconds}s, screen={"ON" if global_vars.screen_on else "OFF"}')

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
        if self.curr_tm.tm_wday < 5:
            if 6 <= self.curr_tm.tm_hour <= 10:
                return True
            elif 16 <= self.curr_tm.tm_hour < 24:
                return True
        else:
            if 6 <= self.curr_tm.tm_hour < 24:
                return True
        return False

    @staticmethod
    def Destroy(self):
        logger.info('Application terminating...')
        global_vars.is_thread_continued = False
        self.destroy()
