# Was ist neu

Hier steht, was sich von Version zu Version ändert. Die Oberfläche zeigt diese Datei unter
„System“ > „Was ist neu“ und über die Versionsnummer in der Seitenleiste.

## 0.1.0 (23.12.2026)

Die erste Version von ReifeOS, gebaut auf der Logik von Pi-Ager 4.1.3.

### Oberfläche

- Übersicht mit dem Schrank als Grafik: Messwerte, Relais an ihrem Platz, Waagen,
  Fleischfühler, laufendes Reifeprogramm, Start und Stopp.
- Verlauf von Temperatur, Feuchte, Gewicht und Fleischfühlern mit Zoom, auch am Handy. Jeder
  Messwert hat seine eigene Farbe und lässt sich einzeln ausblenden.
- Regelung mit Leiste für ungespeicherte Änderungen; Sollwerte lassen sich auch in die
  laufende Phase des Programms übernehmen.
- Editor für Reifeprogramme, Import und Export als CSV wie bei Pi-Ager.
- Waagen mit Tara und dem Kalibrier-Assistenten.
- Hardware: verbaute Komponenten im Browser ändern, Feuchte-Korrektur, Fühlertypen, Schalter,
  Firmware fürs Nextion-Display.
- Eigene Firmware „ReifeOS“ für das Display am Schrank: große Zahlen, Programmtag, Regelung,
  QR-Code zur Oberfläche und Warnungen in Rot. Sie kommt unter „Hardware“ > „Display“ aufs
  Gerät; mit „Classic Pi-Ager“ bleiben Pi-Agers Seiten. Beide Firmwares sind für alle Modelle
  dabei, die Pi-Ager kennt, eine Datei muss niemand suchen.
- Benachrichtigungen per E-Mail, Pushover, Telegram, WhatsApp (OpenWA) und MQTT.
- System: WLAN, Hotspot, Uhrzeit, Backup auf eine NFS-Freigabe, Passwort, Neustart.
- Ereignisse zum Quittieren, als CSV-Datei, und das Protokoll des Dienstes ohne SSH.
- Webcam mit Licht-Schalter.
- Hell, dunkel oder wie das Gerät; Deutsch oder Englisch.
- Lässt sich als App aufs Handy legen (über HTTPS auch auf Android als echte App).

### Regelung und Hardware

- Klimaregelung, Timer, Abtauen und Kompressorschutz wie Pi-Ager, geprüft im
  Vergleichstest gegen aufgezeichnete Pi-Ager-Daten.
- Klimasensoren SHT3x, SHT85, SHT4x und AHT, MiThermometer über Bluetooth, Fleischfühler und
  Stromsensor am MCP3204, Waagen mit HX711, Nextion-Display, Webcam.
- Überwachung mit Grenzwerten, Stromausfall (USV), Türschalter und Summer.

### Unter der Haube

- Ein Dienst in Python statt PHP und mehrerer Skripte; die Datenbank wird nur von ihm
  geschrieben, Einstellungen gehen nicht mehr verloren.
- Ein Systemhelfer erledigt das wenige, das root braucht, statt sudo für den Webserver.
- Das Protokoll übersteht einen Neustart, und hängt der ganze Pi, startet ihn der
  Hardware-Wächter nach 15 Sekunden neu.
- Import der Pi-Ager-Datenbank mit Verlauf, Programmen und Einstellungen.
- Läuft auch hinter einem Reverse-Proxy mit HTTPS (etwa Nginx Proxy Manager); Login-Sperre
  und Live-Werte funktionieren dort wie im Heimnetz.
