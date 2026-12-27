# Shield Playback

Home Assistant integration that reports reliably whether something is playing on an NVIDIA Shield. It reads the Android media sessions over ADB. No app on the Shield, no MQTT.

*Deutsche Anleitung:*

Meldet Home Assistant, ob auf der NVIDIA Shield etwas läuft, auch bei Apps, die keinen Titel melden (z. B. Netflix). Auf der Shield muss nichts installiert werden, nur das Netzwerk-Debugging (ADB) muss an sein.

## Installation über den Marketplace (früher HACS)

1. Marketplace (bis Home Assistant 2026.10: HACS) öffnen und ein benutzerdefiniertes Repository hinzufügen
2. `https://github.com/kellhogs/shield-playback` eintragen, Typ **Integration**
3. **Shield Playback** herunterladen und Home Assistant neu starten
4. **Einstellungen > Geräte & Dienste > Integration hinzufügen > Shield Playback**

Die Shield muss beim Einrichten an sein. Fragt der Fernseher, ob Debugging erlaubt werden soll, bestätige das dort innerhalb von 45 Sekunden. Ist die Integration „NVIDIA Shield“ schon gekoppelt, wird deren ADB-Schlüssel mitbenutzt.

**Manuell:** den Ordner `custom_components/shield_playback` nach `/config/custom_components/` kopieren und neu starten.

## Zustände

| Zustand | Bedeutung |
|---|---|
| `playing` | Eine App spielt ab, auch ohne Titel |
| `paused` | Die App, die zuletzt gespielt hat, ist pausiert |
| `buffering` | Wiedergabe startet gerade |
| `idle` | Shield ist an, es läuft nichts |
| `off` | Shield ist im Standby |
| `unavailable` | Seit mindestens 20 Sekunden keine Verbindung |

Attribute:

- `app_id`, `app_name`: App, die abspielt
- `media_title`: Titel, falls die App einen meldet
- `media_artist`: Künstler (Spotify, YouTube Music), sonst `subtitle`
- `media_position`: Abspielposition
- `foreground_app`: App im Vordergrund
- `sessions`: alle Media-Sessions, zur Fehlersuche

### Mehr Infos bei Moonfin und Jellyfin

Ist in Home Assistant die Jellyfin-Integration eingerichtet, können Titel, Serie, Staffel, Folge, Länge und Cover von dort kommen. Ob gespielt oder pausiert wird, meldet weiterhin die Shield selbst.

- Jellyfin-Player mit "Shield" im Namen werden automatisch gefunden und genutzt.
- Heißt dein Player anders, wähle ihn in den Einstellungen der Integration aus.
- Legt Jellyfin später neue Player mit "Shield" im Namen an, kommen sie automatisch dazu. Abgewählte bleiben draußen.
- Wird kein Player gefunden, ist Jellyfin aus. Alles andere funktioniert trotzdem.
- Unter **Jellyfin nutzen** lässt es sich ganz abschalten. Dann kommen alle Daten nur von der Shield.

## Steuerung

- **Wiedergabe:** Abspielen, Pause, Stopp, vor und zurück, je nachdem, was die laufende App erlaubt
- **Springen:** nur bei Moonfin und Jellyfin, über die Jellyfin-Integration
- **Ein und aus:** Shield aufwecken oder in den Standby schicken
- **Quelle:** bekannte installierte Apps starten, z. B. Netflix

Die Lautstärke steuert die Integration nicht. Dafür ist der Verstärker oder Fernseher zuständig.

## Weitere Sensoren

- **Auflösung** und **Bildrate** des HDMI-Ausgangs
- **HDR**: SDR, HDR10 oder HLG. Bei kopiergeschützten Videos (z. B. Prime Video) unterscheidet die Shield SDR und Dolby Vision hier nicht, dann steht der Sensor auf "unbekannt".
- **Bildschirmschoner** (an/aus)
- **Temperatur**, **freier Speicher** und **letzter Neustart**, alle 5 Minuten aktualisiert
- **Tonmodus**: Format, das die Shield gerade ausgibt, z. B. Dolby TrueHD, Dolby Digital Plus oder PCM 5.1. Ob darin Atmos steckt, meldet die Shield nicht, das zeigt nur der Receiver.
- **Tonmodus Receiver** (optional): Modus, mit dem der AV-Receiver den Ton wiedergibt, z. B. Dolby Atmos

Ein Denon- oder Marantz-Receiver aus der Integration "Denon AVR" wird automatisch gefunden und genutzt. Ein anderer Receiver lässt sich in den Einstellungen auswählen, und mit **AV-Receiver nutzen** lässt sich der Sensor abschalten. Ohne Receiver gibt es ihn nicht.

Liest eine Shield-Version einen Wert nicht aus, bleibt der Sensor auf "unbekannt".

## Verhalten

Alte pausierte Sitzungen anderer Apps werden ignoriert. Abgefragt wird jede Sekunde, im Standby alle 5 Sekunden.

## Grenzen

- Netflix gibt weder Titel noch Folge heraus.
- Die Gesamtlänge gibt es nur über Jellyfin. Ohne sie zeigt Home Assistant keinen Fortschrittsbalken.
- Ausprobiert mit Netflix auf einer NVIDIA Shield. Andere Apps sollten funktionieren, sind aber noch nicht geprüft.

## Fehlersuche

Gerät öffnen > drei Punkte > **Diagnose herunterladen**. Darin stehen Antworten der Shield und Auszüge aus ihrem Systemprotokoll. Sie können Titel der laufenden Medien und andere Gerätedaten enthalten, prüfe sie also vor dem Teilen.

ADB gibt weitreichenden Zugriff auf die Shield. Schalte das Netzwerk-Debugging nur in einem Netz ein, dem du vertraust.

---

Unabhängiges Projekt, nicht mit NVIDIA oder Netflix verbunden.

Lizenz: MIT
