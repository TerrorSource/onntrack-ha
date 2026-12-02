DOMAIN = "onntrack"
CONF_IMEI = "imei"
CONF_VEHICLE_TYPE = "vehicle_type"

API_BASE = "https://platform.onntrack.nl/v3/new"
API_LOGIN = f"{API_BASE}/homepage/login"
API_MONITOR = f"{API_BASE}/newMonitor/getMonitorInfo"

DEFAULT_SCAN_INTERVAL = 60  # seconden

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

# De inlogpagina van Onntrack versleutelt het wachtwoord met AES-128-ECB (PKCS7)
# met deze vaste sleutel uit hun eigen webcode (VUE_APP_AES_KEY) en stuurt de
# hex-waarde mee. Geen geheim: het is gewoon hoe hun loginformulier werkt.
LOGIN_AES_KEY = b"p.*d]*gQ3pp5=y5#"

# Foutcodes
CODE_SUCCESS = 10000
CODE_ALT_SUCCESS = 0
CODE_TOKEN_MISSING = 10005
CODE_TOKEN_INVALID = 10006
CODE_CAPTCHA_REQUIRED = 20227
