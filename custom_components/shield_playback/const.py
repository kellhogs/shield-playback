"""Konstanten für Shield Playback."""

DOMAIN = "shield_playback"
DEFAULT_PORT = 5555

POLL_AWAKE = 1.0  # Sekunden zwischen zwei Abfragen, solange die Shield wach ist
POLL_ASLEEP = 5.0  # ... und im Standby
FOREGROUND_EVERY = 5  # Vordergrund-App nur bei jeder n-ten Abfrage lesen
COMMAND_TIMEOUT = 10.0
UNAVAILABLE_AFTER = 20.0  # kurze Verbindungsabbrüche nicht als "unavailable" melden
RETRY_MIN = 3.0
RETRY_MAX = 60.0
