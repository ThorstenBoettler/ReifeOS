# Prüfen am Test-Pi (ab Phase 2)

Jeder Hardware-Schritt aus Phase 2 endet mit einer Prüfung am Test-Pi. Hier steht, was
dafür angeschlossen wird und welche Befehle zu welchem Ergebnis führen sollen. Vorher
immer den aktuellen Stand aufspielen (im Hauptordner des Repositorys am Mac):

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

Am Test-Pi hängt nur Niederspannung. Es wird kein Gerät mit 230 V angeschlossen, die
LEDs auf dem Relaismodul zeigen, was geschaltet wird.

## 2.1 Relais und GPIO

### Anschließen

Pi ausschalten, dann das Relaismodul so verbinden wie im Schrank:

| Relais      | GPIO | Pin am Pi |
| ----------- | ---: | --------: |
| Heizung     |    3 |         5 |
| Kühlung     |    4 |         7 |
| Befeuchter  |   18 |        12 |
| Abluft      |   23 |        16 |
| Umluft      |   24 |        18 |
| UV-Licht    |   25 |        22 |
| Licht       |    8 |        24 |
| Entfeuchter |    7 |        26 |

Die Stromversorgung des Moduls wie im Schrank, meist `VCC` an Pin 2 (5 V) und `GND` an
Pin 6. Die Tabelle zeigt auch `reifeos relay list` am Pi. Die üblichen Module schalten
bei 0 V ein, so wie bei Pi-Ager. Ein Modul, das bei 3,3 V einschaltet, braucht in
`/etc/reifeos/reifeos.toml` unter `[hardware]` die Zeile `relays_active_low = false`.

### Startzustand festlegen (einmalig)

Damit kein Relais anzieht, solange der Pi startet, setzt die Firmware die Relais-Pins
wenige Sekunden nach dem Einschalten auf „aus“. Ohne diese Einstellung hängen die Pins
von Befeuchter, Abluft, Umluft und UV-Licht bis zum ersten `reifeos relay` nur an einem
schwachen Pull-down des Pi, und das ist bei einem Modul, das bei 0 V einschaltet, kein
sicherer Zustand. Pi-Ager setzt das nicht. Wer den Test-Pi nach
[Einrichtung](einrichtung.md) vor Schritt 2.1 aufgesetzt hat, ergänzt die Zeile einmal:

```sh
echo 'gpio=3,4,7,8,18,23,24,25=op,dh' | sudo tee -a /boot/firmware/config.txt
sudo reboot
```

`op,dh` heißt Ausgang mit 3,3 V, also aus. Bei `relays_active_low = false` muss es
`op,dl` sein.

### Prüfen

```sh
ssh -t pi@reifeos-test.local

reifeos relay list                 # Belegung, ohne etwas zu schalten
reifeos relay test                 # jedes Relais nacheinander 2 s an
reifeos relay on cooling           # Kühlung an, bis Ctrl+C
reifeos relay on heating uv --for 10
```

Erwartet:

- Beim Einschalten des Pi und während er startet, klickt kein Relais.
- Nach `reifeos relay` bleiben alle Relais aus, auch wenn der Befehl beendet ist.
- `reifeos relay test` lässt jede LED einmal aufleuchten, in der Reihenfolge der Ausgabe,
  und es leuchtet nie mehr als eine.
- Bei `reifeos relay on ...` leuchten genau die genannten Relais, nach Ctrl+C oder nach
  `--for` sind alle aus. Die Ausgabe endet mit „Alle Relais aus.“

**Fertig, wenn:** Jedes Relais lässt sich am Test-Pi gezielt schalten.

Falls ein Relais beim Start kurz anzieht, falsch herum schaltet oder `reifeos relay`
einen Fehler meldet, die Ausgabe in den Thread kopieren.
