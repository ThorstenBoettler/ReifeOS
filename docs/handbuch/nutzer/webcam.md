# Webcam und Timelapse

## Livebild

<img src="../bilder/webcam.webp" alt="Das Livebild der Webcam" width="640">

Beim Öffnen nimmt ReifeOS ein Bild auf (hier im Beispiel ist es gezeichnet). „Neues Bild“ holt
das nächste, „Alle 30 Sekunden ein neues Bild“ macht das von selbst, und „Bild speichern“ legt
es auf dein Gerät.

Darunter schaltet man das **Licht** im Schrank. „Licht an“ lässt es an, bis man „Zurück zur
Zeitsteuerung“ wählt. Danach gilt wieder, was unter [Regelung](regelung.md#licht-und-uv-licht)
eingestellt ist.

## Timelapse

Eine Timelapse ist ein Zeitraffer der Reifung: ReifeOS macht in festen Abständen ein Bild und
schaltet dafür kurz das Licht an. Aus den Bildern wird ein Video.

![Eine laufende Timelapse und die Liste aller Aufnahmen](../bilder/timelapse.webp)

**Aufnehmen:** Unter „Ein Bild“ den Abstand wählen, einen Namen eintragen und „Aufnahme
starten“. Läuft gerade ein Reifeprogramm, endet die Aufnahme mit ihm, sonst läuft sie, bis man
sie beendet. Mit „Jedes Reifeprogramm aufnehmen“ beginnt und endet sie künftig von selbst.

Ein Bild pro Stunde reicht für eine Reifung über Wochen: 28 Tage ergeben 672 Bilder und gut eine
halbe Minute Video. Sehr kurze Abstände nutzen das Relais fürs Licht unnötig ab.

**Ansehen und speichern:** „Ansehen“ spielt die Bilder ab, in drei Geschwindigkeiten. „Video
erstellen“ macht daraus eine Videodatei zum Speichern oder Teilen, auf Wunsch mit Tag und
Uhrzeit im Bild. Das rechnet dein Gerät, nicht der Pi. Die Seite muss so lange offen bleiben.
Über eine https-Adresse geht es viel schneller als über http.

**Aufbewahren:** Die Bilder liegen nur auf der SD-Karte und sind in keinem Backup. Was du
behalten willst, speichere als Video. Sind auf der Karte weniger als 1 GB frei, pausiert die
Aufnahme.
