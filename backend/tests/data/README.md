# Testdaten

`pi-ager-9caf293.sqlite3` ist die Beispiel-Datenbank aus Pi-Ager
(`var/www/config/pi-ager.sqlite3`, Commit `9caf293`,
https://github.com/Tronje-the-Falconer/Pi-Ager), GPL v3. Sie enthält die
mitgelieferten Reifetabellen, Einstellungen und Waagenkalibrierungen, aber keinen
Messverlauf. Die Tests für den Import (Schritt 1.6) ergänzen den Verlauf in einer Kopie.

`webcam-160x120.jpg` ist ein kleines, mit libjpeg (Pillow, ohne Optimierung) erzeugtes
Testbild mit den Standard-Huffman-Tabellen. Die Tests der Webcam (Schritt 3.6) entfernen
die Tabellen daraus, wie viele USB-Webcams sie weglassen, und prüfen, dass ReifeOS genau
diese Tabellen wieder einsetzt.
