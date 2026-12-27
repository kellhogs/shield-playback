"""Konstanten für Shield Playback."""

DOMAIN = "shield_playback"
DEFAULT_PORT = 5555
CONF_USE_JELLYFIN = "use_jellyfin"
CONF_JELLYFIN_PLAYERS = "jellyfin_players"
CONF_JELLYFIN_EXCLUDED = "jellyfin_excluded"
CONF_USE_RECEIVER = "use_receiver"
CONF_RECEIVER = "receiver"
SCREENSAVER_APP = "com.google.android.backdrop"

POLL_AWAKE = 1.0  # Sekunden zwischen zwei Abfragen, solange die Shield wach ist
POLL_ASLEEP = 5.0  # ... und im Standby
FOREGROUND_EVERY = 5  # Vordergrund-App nur bei jeder n-ten Abfrage lesen
COMMAND_TIMEOUT = 10.0
POSITION_TOLERANCE = 2.5  # Sekunden, erst ab dieser Abweichung neu melden
UNAVAILABLE_AFTER = 20.0  # kurze Verbindungsabbrüche nicht als "unavailable" melden
OUTPUT_EVERY = 10.0  # Bild- und Tonausgabe
SYSTEM_EVERY = 300.0  # Temperatur, Speicher
RETRY_MIN = 3.0
RETRY_MAX = 60.0

CAST_RECEIVER = "com.google.android.apps.mediashell"
APP_NAMES = {
    "com.netflix.ninja": "Netflix",
    "com.amazon.amazonvideo.livingroom": "Prime Video",
    "com.disney.disneyplus": "Disney+",
    "org.moonfin.androidtv": "Moonfin",
    "org.jellyfin.androidtv": "Jellyfin",
    "com.plexapp.android": "Plex",
    "com.spotify.tv.android": "Spotify",
    "com.google.android.youtube.tv": "YouTube",
    "com.google.android.youtube.tvmusic": "YouTube Music",
    CAST_RECEIVER: "Google Cast",
}
JELLYFIN_APPS = {"org.moonfin.androidtv", "org.jellyfin.androidtv"}
MUSIC_APPS = {"com.spotify.tv.android", "com.google.android.youtube.tvmusic"}
# Manche Apps melden statt eines Titels nur ihren eigenen Namen.
PLACEHOLDER_TITLES = {"com.amazon.amazonvideo.livingroom": "PrimeVideo"}

# android.view.KeyEvent
KEY_STOP = 86
KEY_NEXT = 87
KEY_PREVIOUS = 88
KEY_PLAY = 126
KEY_PAUSE = 127
KEY_SLEEP = 223
KEY_WAKEUP = 224
