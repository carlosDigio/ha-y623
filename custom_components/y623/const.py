"""Constants for the Y623 camera integration."""

from datetime import timedelta

DOMAIN = "y623"
DEFAULT_PORT = 8623
DEFAULT_RTSP_PORT = 554
UPDATE_INTERVAL = timedelta(seconds=60)
OFFLINE_AFTER = timedelta(minutes=3)
STILL_CACHE_SECONDS = 60

CONF_HA_URL = "ha_url"
CONF_WEBHOOK_ID = "webhook_id"

SUBENTRY_PHONE = "phone"
CONF_ADDRESS = "address"
MAX_PHONES = 10  # limit of the camera
PHONE_RECENT_S = 45  # heard this recently: counts as being there
PHONE_POLL_S = 2
MISSED_S = 300  # after a restart, alert about a detection this recent

SIGNAL_PERSON = "y623_person_{}"
SIGNAL_KNOWN = "y623_known_{}"
SIGNAL_DETECTION = "y623_detection_{}"
