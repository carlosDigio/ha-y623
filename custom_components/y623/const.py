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

SIGNAL_PERSON = "y623_person_{}"
