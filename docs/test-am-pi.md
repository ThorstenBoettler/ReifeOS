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

Ohne Relaismodul lässt sich das an den Pins selbst prüfen: In einer SSH-Sitzung
`reifeos relay on cooling` laufen lassen und in einer zweiten
`pinctrl get 3,4,7,8,18,23,24,25` aufrufen. Bei Modulen, die bei 0 V einschalten, zeigt
ein eingeschaltetes Relais `lo` und ein ausgeschaltetes `hi`.

## 2.2 Klimasensoren

### Anschließen

Der Klimasensor hängt seit der [Einrichtung](einrichtung.md) am I2C-Bus 3 (Pins 1, 9, 11
und 13). `ls /dev/i2c-3` muss die Datei zeigen (die Installation lädt dafür das
Kernelmodul `i2c-dev`), und `i2cdetect -y 3` zeigt den Sensor, ein SHT3x unter `44`.

In `/etc/reifeos/reifeos.toml` steht unter `[hardware]`, welcher Sensor es ist. Ohne
Eintrag gilt ein SHT3x an Adresse 0x44 auf Bus 3, also das, was bei Pi-Ager „SHT3x“ heißt.
Ein anderer Sensor bekommt eine Zeile wie `sensor_type = "sht4x"` (Typen und Adressen
stehen in den Kommentaren der [Vorlage](../backend/deploy/reifeos.toml)).

### Sensor ablesen

```sh
ssh -t pi@reifeos-test.local

reifeos sensor            # einmal ablesen
reifeos sensor --watch    # alle 2 s, Ende mit Ctrl+C
```

Erwartet: Temperatur und Feuchte wie im Raum, z. B. `Innen  SHT3x an 0x44 (I2C-Bus 3):
21,3 °C   48,2 %`. Wer den Sensor bei `--watch` kurz anhaucht, sieht die Feuchte steigen.

### Dienst mit echter Hardware und abgezogener Sensor

Den Dienst auf echte Hardware umstellen: in `/etc/reifeos/reifeos.toml` unter
`[hardware]` die Zeile `backend = "simulator"` in `backend = "raspberry_pi"` ändern.

```sh
sudo nano /etc/reifeos/reifeos.toml      # backend = "raspberry_pi"
sudo systemctl restart reifeos
journalctl -u reifeos -f                 # Log mitlesen, Ende mit Ctrl+C
```

Der Dienst startet und schaltet alle Relais aus. Solange der Sensor liefert, schreibt
er mit `log_level = "INFO"` nichts weiter ins Log.

Dann den Stecker des Sensors abziehen (die Stromversorgung des Pi bleibt an). Nach etwa
30 Sekunden (drei Messungen im Abstand von 10 s) erscheinen:

```text
Reading climate failed: SHT3x an 0x44 (I2C-Bus 3) antwortet nicht. Kabel und Adresse prüfen.
Event sensor_failed: SHT3x an 0x44 (I2C-Bus 3) antwortet nicht. ...
Event safe_state_entered:  {'reasons': ['climate_sensor_failed']}
```

Der Dienst läuft weiter (`systemctl status reifeos` zeigt `active (running)`). Den Sensor
wieder anstecken: Bei der nächsten Messung folgen `Event sensor_recovered` und
`Event safe_state_left`.

Solange der Dienst mit `backend = "raspberry_pi"` läuft, gehören ihm die Relais.
`reifeos relay` geht dann erst nach `sudo systemctl stop reifeos`.

**Fertig, wenn:** Der Test-Pi zeigt plausible Werte, und ein abgezogener Sensor löst einen
Alarm aus statt eines Absturzes.
