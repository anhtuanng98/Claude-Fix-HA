"""Constants for Claude Fix HA."""

from __future__ import annotations

DOMAIN = "claude_fix_ha"
NAME = "Claude Assistant"

ANTHROPIC_API_URL = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"

CONF_API_KEY = "api_key"
CONF_MODEL = "model"
CONF_MODE = "mode"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_LANGUAGE = "language"
CONF_INCLUDE_WARNINGS = "include_warnings"
CONF_INCLUDE_ADDONS = "include_addons"
CONF_INCLUDE_HOST = "include_host"
CONF_REDACT = "redact"
CONF_NOTIFY = "notify"
CONF_MAX_TURNS = "max_turns"
CONF_CAMERAS = "cameras"
CONF_PROFILE_DOMAINS = "profile_domains"
CONF_AUTO_RESTORE = "auto_restore"

MODE_SUGGEST = "suggest"
MODE_AUTO_SAFE = "auto_safe"
MODE_AUTO_FULL = "auto_full"
MODES = [MODE_SUGGEST, MODE_AUTO_SAFE, MODE_AUTO_FULL]

MODELS = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"]

DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_MODE = MODE_SUGGEST
DEFAULT_SCAN_INTERVAL = 60  # minutes, 0 = manual only
DEFAULT_LANGUAGE = "vi"
DEFAULT_INCLUDE_WARNINGS = False
DEFAULT_INCLUDE_ADDONS = True
DEFAULT_INCLUDE_HOST = False
DEFAULT_REDACT = True
DEFAULT_NOTIFY = True
DEFAULT_MAX_TURNS = 12
DEFAULT_PROFILE_DOMAINS = "homekit_controller, matter"
DEFAULT_AUTO_RESTORE = True

LANGUAGES = {"vi": "Vietnamese (tiếng Việt)", "en": "English"}

SIGNAL_UPDATE = f"{DOMAIN}_update"
EVENT_REPORT = f"{DOMAIN}_report"
NOTIFICATION_ID = f"{DOMAIN}_report"

SERVICE_ANALYZE = "analyze"
SERVICE_CLEAR = "clear_history"
SERVICE_SAVE_PROFILES = "save_device_profiles"
SERVICE_RESTORE_PROFILE = "restore_device_profile"
SERVICE_LIST_PROFILES = "list_device_profiles"

PANEL_URL = "claude-assistant"
PANEL_STATIC = "/claude_fix_ha_static"
PANEL_COMPONENT = "claude-fix-ha-panel"

STORAGE_VERSION = 1

# Limits that keep requests (and cost) bounded.
MAX_CORE_ENTRIES = 40
MAX_LINES_PER_ADDON = 60
ADDON_LOG_LINES = 300
SUPERVISOR_LOG_LINES = 300
MAX_TOOL_OUTPUT = 12000
MAX_TRACEBACK = 3000
HISTORY_SIZE = 10
