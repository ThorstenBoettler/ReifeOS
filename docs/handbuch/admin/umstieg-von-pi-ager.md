# Umstieg von Pi-Ager

ReifeOS übernimmt aus Pi-Ager Reifeprogramme, Einstellungen, Kalibrierungen und den ganzen
Verlauf. Die Hardware bleibt, wie sie ist, nur die alten Klimasensoren DHT11, DHT22 und SHT75
kennt ReifeOS nicht. Das hier geht am besten mit **leerem Schrank** oder an einem Tag, an dem du
dabei bist.

**Nimm eine zweite SD-Karte.** Die Karte mit Pi-Ager bleibt unverändert und ist dein Rückweg.

Zugangsdaten (E-Mail, Pushover, Telegram, MQTT) übernimmt ReifeOS absichtlich nicht. Die trägst
du neu ein.

Dieses Kapitel braucht SSH, also die Befehlszeile. `<benutzer>` und `<pi-ager>` sind Platzhalter
für deinen Benutzernamen und den Namen des Pi.

## 1. Kopie der Pi-Ager-Datenbank holen

Pi-Ager darf dabei weiterlaufen. Am Computer:

```sh
ssh -t <benutzer>@<pi-ager>.local 'sudo sqlite3 /var/www/config/pi-ager.sqlite3 ".backup /tmp/kopie.sqlite3" && sudo chmod 644 /tmp/kopie.sqlite3'
scp <benutzer>@<pi-ager>.local:/tmp/kopie.sqlite3 pi-ager.sqlite3
ssh -t <benutzer>@<pi-ager>.local 'sudo rm /tmp/kopie.sqlite3'
```

Die Datei enthält deine Zugangsdaten aus Pi-Ager. Bitte nicht weitergeben.

Unter Windows gibt es `ssh` und `scp` in der PowerShell genauso.

## 2. ReifeOS auf die zweite Karte

Wie unter [Installation](installation.md), mit eingeschaltetem SSH. Dann Pi ausschalten, Karte
tauschen, einschalten. Noch nichts einstellen, auch kein Passwort.

## 3. Importieren

Kopie auf den Pi legen und einlesen:

```sh
scp pi-ager.sqlite3 <benutzer>@reifeos.local:/tmp/pi-ager.sqlite3
ssh -t <benutzer>@reifeos.local
```

Weiter auf dem Pi:

```sh
sudo systemctl stop reifeos
sudo sh -c 'rm -f /var/lib/reifeos/reifeos.sqlite3*'      # nur auf der frischen Karte: leere Datenbank weg
sudo chown reifeos /tmp/pi-ager.sqlite3
sudo -u reifeos reifeos import-piager /tmp/pi-ager.sqlite3
sudo rm /tmp/pi-ager.sqlite3
sudo systemctl start reifeos
```

Der Import sagt, was er übernommen hat. Ein Verlauf von mehreren Jahren kann ein paar Minuten
dauern.

Lief in Pi-Ager gerade ein Reifeprogramm, macht ReifeOS in derselben Phase und Stunde weiter.

## 4. Nachsehen

1. `http://reifeos.local:8080` öffnen und das Passwort festlegen.
2. Unter [Hardware](hardware.md#verbaute-komponenten) die eingebauten Teile eintragen. Das steht
   nicht in der Datenbank von Pi-Ager.
3. Unter [Regelung](../nutzer/regelung.md) die übernommenen Werte mit denen aus Pi-Ager
   vergleichen.
4. In der [Übersicht](../nutzer/uebersicht.md) eine Stunde lang zusehen: Stimmen die Messwerte?
   Schalten die Geräte richtig?
5. [Benachrichtigungen](benachrichtigungen.md) und [Backup](backup.md) einrichten.

In den ersten Tagen lohnt ein täglicher Blick in Verlauf und Ereignisse.

## Zurück zu Pi-Ager

ReifeOS unter „System“ herunterfahren, Strom trennen, die alte Karte einstecken, Strom an.
Pi-Ager macht mit seinen alten Einstellungen weiter. Die Zeit dazwischen fehlt in seinem
Verlauf.
