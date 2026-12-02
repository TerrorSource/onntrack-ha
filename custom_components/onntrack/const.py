DOMAIN = "onntrack"
CONF_IMEI = "imei"
CONF_VEHICLE_TYPE = "vehicle_type"

API_BASE = "https://platform.onntrack.nl/v3/new"
API_LOGIN = f"{API_BASE}/homepage/login"
API_MONITOR = f"{API_BASE}/newMonitor/getMonitorInfo"
API_STATISTICS = f"{API_BASE}/newEquipment/getStatistics"
API_DEVICE_LIST = f"{API_BASE}/newEquipment/queryEquipmentList"
# Waarde die de website stuurt voor een eindgebruiker-account
USER_TYPE_END_USER = 3

# Adaptief pollen: snel tijdens een rit, rustig bij stilstand/offline
MOVING_SCAN_INTERVAL = 30  # seconden
PARKED_SCAN_INTERVAL = 600  # seconden
# Wachttijd na een captcha-/te-vaak-blokkade van het platform
RATE_LIMIT_RETRY = 900  # seconden

DEFAULT_VEHICLE_TYPE = "other"
VEHICLE_TYPES = ["car", "van", "truck", "motorbike", "scooter", "other"]
VEHICLE_ICONS = {
    "car": "mdi:car",
    "van": "mdi:van-utility",
    "truck": "mdi:truck",
    "motorbike": "mdi:motorbike",
    "scooter": "mdi:moped",
    "other": "mdi:map-marker",
}

# Foutcodes
CODE_SUCCESS = 10000
CODE_ALT_SUCCESS = 0
CODE_TOKEN_MISSING = 10005
CODE_TOKEN_INVALID = 10006
CODE_CAPTCHA_REQUIRED = 20227  # cust.validCodeError: te veel mislukte pogingen
CODE_RATE_LIMITED = 20229  # cust.RequestFrequently
