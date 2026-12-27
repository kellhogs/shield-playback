"""Konstanten für Shield Playback."""

DOMAIN = "shield_playback"
DEFAULT_PORT = 5555

POLL_AWAKE = 1.0  # Sekunden zwischen zwei Abfragen, solange die Shield wach ist
POLL_ASLEEP = 5.0  # ... und im Standby
FOREGROUND_EVERY = 5  # Vordergrund-App nur bei jeder n-ten Abfrage lesen
COMMAND_TIMEOUT = 10.0
POSITION_TOLERANCE = 2.5  # Sekunden, erst ab dieser Abweichung neu melden
UNAVAILABLE_AFTER = 20.0  # kurze Verbindungsabbrüche nicht als "unavailable" melden
RETRY_MIN = 3.0
RETRY_MAX = 60.0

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
    "com.google.android.apps.mediashell": "Google Cast",
}
JELLYFIN_APPS = {"org.moonfin.androidtv", "org.jellyfin.androidtv"}
MUSIC_APPS = {"com.spotify.tv.android", "com.google.android.youtube.tvmusic"}
# Manche Apps melden statt eines Titels nur ihren eigenen Namen.
PLACEHOLDER_TITLES = {"com.amazon.amazonvideo.livingroom": "PrimeVideo"}
