import threading
import time
import logging
import os
import asyncio
from dotenv import load_dotenv
import aiohttp
import pysmartthings
import global_vars

# Load environment variables
load_dotenv('/home/pi/home_display/.env')

logger = logging.getLogger('home_display.smartthings')

DEVICE_LABEL = 'Motion Sensor'
# 5 s (12 req/min) still hit SmartThings' rate limit every few minutes; 10 s did not
POLL_INTERVAL = int(os.getenv('SMARTTHINGS_POLL_INTERVAL', '10'))  # seconds between status polls
BACKOFF_START = 30         # first wait after an error
BACKOFF_MAX = 600          # never wait longer than 10 minutes
REQUEST_TIMEOUT = 15


class Smartthings(threading.Thread):
    """Polls the SmartThings motion sensor.

    The device is looked up once; after that every poll is a single
    device-status request over one long-lived HTTP session. On errors
    (429 rate limit, 401, network) the wait doubles up to BACKOFF_MAX
    instead of retrying every second, so a rate limit clears by itself.
    """

    def __init__(self):
        threading.Thread.__init__(self, daemon=True)
        self.token = os.getenv('SMARTTHINGS_TOKEN')
        if not self.token:
            logger.error('SMARTTHINGS_TOKEN not found in environment variables')
            raise ValueError('SMARTTHINGS_TOKEN is required')

        self.val = {
            'is_valid': False,
            'is_motion_detected': False,
            'living_room_temp': 0.0,
            'last_motion_time': time.time(),  # treat startup as recent motion
            'last_update_time': 0.0,          # last successful poll
        }
        global_vars.smartthings_val = self.val

    def run(self):
        logger.info('SmartThings thread started')
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._main())
        finally:
            loop.close()
        logger.info('SmartThings thread stopped')

    async def _main(self):
        backoff = 0
        failures = 0
        device = None
        timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            api = pysmartthings.SmartThings(session, self.token)
            while global_vars.is_thread_continued:
                try:
                    if device is None:
                        device = await self._find_device(api)
                    await device.status.refresh()
                    self._apply(device)
                    if failures:
                        logger.info('SmartThings recovered after %d failed attempt(s)', failures)
                    failures, backoff = 0, 0
                    wait = POLL_INTERVAL
                except Exception as e:
                    failures += 1
                    self.val['is_valid'] = False
                    status = getattr(e, 'status', None)
                    if status == 404:
                        device = None  # device removed/re-added: look it up again
                    backoff = min(BACKOFF_MAX, backoff * 2 if backoff else BACKOFF_START)
                    retry_after = self._retry_after(e)
                    wait = max(backoff, retry_after)
                    # Log the first failure and then only occasionally, not every attempt
                    if failures == 1 or failures % 10 == 0:
                        logger.error('SmartThings poll failed (%s, attempt %d), retrying in %ds: %s',
                                     status or type(e).__name__, failures, wait, str(e)[:200])
                await self._sleep(wait)

    @staticmethod
    async def _find_device(api):
        devices = await api.devices()
        for item in devices:
            if item.label == DEVICE_LABEL:
                logger.info('Using SmartThings device "%s" (%s)', item.label, item.device_id)
                return item
        raise LookupError('device "%s" not found' % DEVICE_LABEL)

    def _apply(self, device):
        motion = bool(device.status.motion)
        self.val['is_motion_detected'] = motion
        if motion:
            if time.time() - self.val['last_motion_time'] > 60:
                logger.info('Motion detected')
            self.val['last_motion_time'] = time.time()
        temp = device.status.temperature
        if temp is not None:
            self.val['living_room_temp'] = temp
        self.val['last_update_time'] = time.time()
        self.val['is_valid'] = True

    @staticmethod
    def _retry_after(e):
        headers = getattr(e, 'headers', None) or {}
        try:
            return int(headers.get('Retry-After', 0))
        except (TypeError, ValueError):
            return 0

    @staticmethod
    async def _sleep(seconds):
        # sleep in short steps so the thread notices shutdown quickly
        end = time.time() + seconds
        while global_vars.is_thread_continued and time.time() < end:
            await asyncio.sleep(min(1.0, end - time.time()))
