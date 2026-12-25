# Was ist neu

Hier steht, was sich von Version zu Version ändert. Die Oberfläche zeigt diese Datei unter
„System“ > „Was ist neu“ und über die Versionsnummer in der Seitenleiste. Die englische Fassung
ist [`CHANGELOG.en.md`](CHANGELOG.en.md), beide haben dieselben Versionen und Einträge.

## 1.0.0 (26.12.2026)

Die erste vollständige Version von ReifeOS, mit Benutzerhandbuch und technischer Dokumentation. An
der Bedienung ändert sich gegenüber 0.24.0 nichts.

### Seit 0.1.0 dazugekommen

- Installation mit einem fertigen SD-Karten-Image. Beim ersten Start ohne WLAN öffnet ReifeOS einen
  Hotspot und führt durch die Einrichtung (0.7.0, 0.8.0).
- Updates im Browser. Klappt eines nicht, kommt die alte Version von selbst zurück (0.8.0).
- Automatische Backups, auch auf eine Windows-Freigabe, und das Einspielen im Browser (0.10.0,
  0.11.0, 0.17.0).
- Mehrere Benutzer mit den Rollen Viewer, User und Admin (0.6.0).
- Reifeprotokoll als PDF und eine eigene Datei, um Reifeprogramme weiterzugeben (0.3.0, 0.4.0).
- Zielgewicht je Waage, mit dem Tag, an dem es voraussichtlich erreicht ist (0.19.0, 0.20.0).
- Timelapse der Reifung und Browser-Push aufs Handy (0.5.0, 0.2.0).
- Auch Ereignisse, Nachrichten und Reifeprotokoll auf Englisch, und weitere Sprachen zum Hochladen
  (0.14.0 bis 0.16.0, 0.21.0).
- Demo-Modus zum Ausprobieren und das Benutzerhandbuch in der Oberfläche, auf Deutsch und Englisch
  (0.22.0 bis 0.24.0).

## 0.24.0 (26.12.2026)

### Neu

- Das Benutzerhandbuch gibt es jetzt auch auf Englisch, mit eigenen Bildern. ReifeOS zeigt es in der
  Sprache, auf die die Oberfläche gestellt ist: auf Deutsch das deutsche, sonst das englische.
- Wer beim Lesen die Sprache umstellt, bleibt im selben Kapitel.

## 0.23.0 (26.12.2026)

### Neu

- ReifeOS hat ein Benutzerhandbuch. Es erklärt alle Funktionen mit Bildern, getrennt nach Nutzern und
  Admins, von der SD-Karte bis zum Reifeprotokoll.
- Das Handbuch ist in ReifeOS eingebaut: Am Computer steht „Benutzerhandbuch“ links unten in der
  Leiste, am Handy unter „Mehr“. Es passt immer zur installierten Version und lässt sich ohne Internet
  lesen, auch im Hotspot des Pi. Es ist auf Deutsch.

### Geändert

- Jede Seite beginnt jetzt oben, auch wenn die vorige weit nach unten gescrollt war. Mit „Zurück“ im
  Browser kommst du wieder an die Stelle, an der du warst.

## 0.22.0 (25.12.2026)

### Neu

- Unter „Hardware“ gibt es einen Demo-Modus zum Ausprobieren und Vorführen. ReifeOS zeigt dann
  einen simulierten Schrank mit einer Kopie deiner Einstellungen, Programme und Benutzer. Ein- und
  ausschalten kann ihn ein Admin, ReifeOS startet dafür jeweils neu.
- Der Demo-Modus hat eigene Daten: In deinen Verlauf kommt nichts Simuliertes, und Nachrichten
  verschickt er nicht. Beim Ausschalten wird alles daraus gelöscht, und es gilt wieder der Stand von
  vorher.
- Solange er an ist, wird der echte Schrank nicht geregelt und nicht überwacht, alle Geräte darin
  sind aus. Darauf weist oben auf jeder Seite ein Hinweis hin. Backups und Updates gibt es so lange
  nicht.
- Läuft ReifeOS mit dem Simulator aus der Konfiguration, schaltest du an derselben Stelle auf die
  echte Hardware um. Die Datei auf dem Pi musst du dafür nicht mehr ändern.

## 0.21.0 (25.12.2026)

### Neu

- ReifeOS kann weitere Sprachen. Unter „System“ > „Weitere Sprachen“ lädt ein Admin eine Vorlage mit
  allen Texten herunter, trägt die Übersetzung ein, selbst oder mit einer KI, und lädt die Datei
  wieder hoch. Danach können alle Benutzer die Sprache neben Deutsch und Englisch wählen.
- Die Sprache gilt für die Oberfläche, Ereignisse, Fehlermeldungen und Reifeprotokolle, und als
  Systemsprache auch für Benachrichtigungen. Das Protokoll des Dienstes und „Was ist neu“ sind dann
  englisch.
- Beim Hochladen prüft ReifeOS jeden Text und nennt die, die so nicht gehen. Was noch fehlt,
  erscheint auf Englisch, auch neue Texte nach einem Update. „Fehlende Texte“ lädt eine Datei nur
  mit diesen herunter.
- Weitere Sprachen sind im Backup enthalten und lassen sich jederzeit ersetzen oder löschen.

### Behoben

- Bekommt ein Benutzer eine neue Rolle, während seine Seite gerade lädt oder keine Verbindung hat,
  zeigt sie danach trotzdem die richtigen Knöpfe. Bisher musste er sie neu laden.

## 0.20.0 (25.12.2026)

### Neu

- ReifeOS meldet sich, wenn ein Zielgewicht erreicht ist, einmal je Zielgewicht. Die Nachricht
  geht an alle Kanäle, die du schon für andere Ereignisse nutzt. Ändern kannst du das unter
  „Benachrichtigungen“ in der Zeile „Zielgewicht erreicht“, auch der Summer ist dort möglich.

### Geändert

- Als erreicht gilt ein Zielgewicht erst, wenn die nächste Stunde es bestätigt. So zählt es nicht,
  wenn jemand das Stück kurz anhebt.

## 0.19.0 (25.12.2026)

### Neu

- Für jede Waage kannst du ein Zielgewicht eingeben, in Gramm oder als Verlust in Prozent. ReifeOS
  rechnet aus dem bisherigen Gewichtsverlauf vor, an welchem Tag es voraussichtlich erreicht ist
  und zwischen welchen Tagen es wahrscheinlich liegt.
- Unter „Waagen“ siehst du dazu den Weg bis zum Ziel als Balken und als Kurve mit der Vorhersage,
  auf der „Übersicht“ den Balken und das Datum, auch am Handy.
- Seit wann das Stück hängt und was es am Anfang wog, erkennt ReifeOS selbst. Das Startgewicht
  kannst du ändern. Ein Datum gibt es, sobald das Stück zwei Tage hängt.
- Hängst du ein anderes Stück an die Waage, merkt ReifeOS das und bittet um ein neues Zielgewicht.

### Geändert

- Waage 2 hat unter „Waagen“ jetzt dieselbe Farbe wie im Verlauf.

## 0.18.0 (25.12.2026)

### Neu

- Das Protokoll des Dienstes gibt es jetzt auf Deutsch und Englisch. Bisher war es ein Gemisch aus
  beidem. Das gilt auch für den Systemhelfer, für Updates und für das Einspielen von Backups.

### Geändert

- „Sprache der Nachrichten“ heißt jetzt „Systemsprache“ und steht unter „System“. Sie gilt für
  Benachrichtigungen und Protokoll und sofort nach der Auswahl. Deine bisherige Wahl bleibt
  erhalten, ohne Auswahl ist alles auf Deutsch.
- Was schon im Protokoll steht, bleibt, wie es ist. Seltene Fehlertexte aus dem System kommen
  weiter auf Englisch.

### Behoben

- „Nur Warnungen und Fehler“ im Protokoll zeigt jetzt auch die Warnungen und Fehler des
  Systemhelfers.

## 0.17.0 (25.12.2026)

### Neu

- Ein Backup lässt sich jetzt im Browser zurückholen, unter „System“ > „Backup einspielen“. Du
  wählst eines der Backups auf dem NAS oder eine Datei von deinem Gerät. Das geht auch auf einem
  neuen Pi, zum Beispiel wenn die SD-Karte kaputt war.
- ReifeOS prüft das Backup zuerst und zeigt, was darin ist: von wann es ist, wer sich damit
  anmelden kann, welche Messwerte und welches Reifeprogramm. Ersetzt wird erst etwas, wenn du es
  bestätigst. Dafür hält ReifeOS ein bis zwei Minuten an.
- Läuft ReifeOS mit dem Backup nicht, kommt der Stand von vorher von selbst zurück.
- Nach dem Einspielen melden sich alle neu an, mit Benutzer und Passwort aus dem Backup.
  Timelapses sind in keinem Backup, die auf dem Pi bleiben.

## 0.16.0 (25.12.2026)

### Neu

- Das Reifeprotokoll als PDF kommt jetzt in der Sprache, in der die Oberfläche gerade steht, also
  auch auf Englisch. Das gilt auch für den Dateinamen und für alle früheren Reifeprozesse.
- Name, Beschreibung und Kommentare eines Programms stehen im Protokoll so, wie du sie eingegeben
  hast.

## 0.15.0 (25.12.2026)

### Neu

- Benachrichtigungen gibt es jetzt auch auf Englisch. Die Sprache wählst du unter
  „Benachrichtigungen“ > „Sprache der Nachrichten“. Sie gilt für alle Kanäle, also E-Mail,
  Pushover, Telegram, WhatsApp, Browser-Push und MQTT. Ohne Auswahl bleiben sie auf Deutsch.
- Steht die Oberfläche auf Englisch, sind auch die Fehlermeldungen englisch, zum Beispiel bei
  einem falschen Passwort, beim WLAN, beim Backup und beim Update.

## 0.14.0 (25.12.2026)

### Neu

- Steht die Oberfläche auf Englisch, sind jetzt auch die Ereignisse englisch. Das gilt auch für
  alle, die schon vor dem Update da waren, und für die Datei von „Als CSV“.
- Benachrichtigungen, zum Beispiel per E-Mail oder Push, kommen weiter auf Deutsch. Eigene Namen
  und seltene Fehlertexte aus dem System zeigt ReifeOS so, wie sie sind.

## 0.13.0 (25.12.2026)

### Neu

- „Was ist neu“ gibt es jetzt auch auf Englisch, mit allen bisherigen Versionen. Steht die
  Oberfläche auf Englisch, erscheint der englische Text, auch das Datum in dieser Schreibweise.
- Auch was ein Update bringt, steht unter „System“ > „Update“ dann auf Englisch. Das gilt für
  Updates, die von 0.13.0 oder einer neueren Version aus starten.

## 0.11.2 (25.12.2026)

### Behoben

- Vor einem Update zeigt „System“ > „Update“ jetzt alles, was seit der laufenden Version neu ist,
  mit einer Überschrift je Version. Bisher stand dort nur, was in der allerletzten Version
  dazukam; was in den Versionen dazwischen neu war, fehlte.

## 0.11.1 (25.12.2026)

### Geändert

- Alte Backups löscht ReifeOS nur noch, wenn sie automatisch entstanden sind. Von Hand erstellte
  Backups zählen nicht mit und bleiben auf dem NAS liegen, bis du sie selbst löschst.
- Das gilt auch für alle Backups von vor 0.11.0, denn die entstanden alle von Hand.
- Unter „System“ > „Backup“ heißt „Anzahl behalten“ jetzt „Automatische behalten“ und steht beim
  Schalter „Automatisch sichern“.

## 0.11.0 (25.12.2026)

### Neu

- Das Backup kommt jetzt auf Wunsch von selbst: Unter „System“ > „Backup“ gibt es den Schalter
  „Automatisch sichern“, dazu den Abstand in Tagen (1 bis 365) und die Uhrzeit.
  Vorgeschlagen sind 7 Tage und 3 Uhr nachts. Ohne den Schalter bleibt alles wie bisher.
- Das erste automatische Backup kommt beim nächsten Mal zu dieser Uhrzeit. Wann das ist, steht
  unter dem Schalter.
- War der Pi zu der Zeit aus, holt er das Backup etwa fünf Minuten nach dem nächsten Start nach.
  Klappt es nicht, zum Beispiel weil das NAS aus ist, gibt es wie bisher das Ereignis „Backup
  gescheitert“, und der nächste Versuch kommt am Tag darauf zur selben Uhrzeit.
- Automatische Backups erkennt man am Dateinamen, er endet auf `_auto.tar.gz`. „Anzahl
  behalten“ gilt für automatische und von Hand erstellte zusammen.

## 0.10.1 (24.12.2026)

### Geändert

- Vor jedem Backup prüft ReifeOS zuerst die Verbindung zur Freigabe: verbinden, eine kleine
  Probedatei schreiben und wieder löschen. Erst danach entsteht die Backup-Datei. Stimmt etwas
  nicht, steht der Grund sofort da. Bisher fiel das erst auf, wenn die Datei fertig gepackt war.
- Unter „System“ > „Backup“ prüft auch „Speichern“ gleich die Verbindung und zeigt das Ergebnis.
  Gespeichert wird in jedem Fall, auch wenn das NAS gerade aus ist.
- Beides gilt für SMB und für NFS.

### Behoben

- Bei NFS steht jetzt verständlich da, wenn das NAS unter dem Namen nicht zu finden ist oder die
  Freigabe nur zum Lesen freigegeben ist.

## 0.10.0 (24.12.2026)

### Neu

- Das Backup geht jetzt auch auf eine Freigabe mit Benutzer und Passwort: Unter „System“ >
  „Backup“ gibt es neben NFS die Art „SMB (Windows-Freigabe)“. Das ist die normale Freigabe von
  Synology, QNAP, TrueNAS, FRITZ!Box und Windows. NFS selbst kennt kein Passwort und bleibt, wie
  es war.
- Die Freigabe heißt zum Beispiel `//nas.local/backup`, auch mit einem Ordner dahinter. Die
  Schreibweisen von Windows (`\\nas\backup`) und vom Mac (`smb://nas/backup`) gehen auch.
- Das Passwort liegt nicht in der Datenbank, sondern bei den anderen Zugangsdaten, die nur der
  Dienst lesen darf. Die Seite zeigt es nie wieder an. Leer gelassen bleibt das gespeicherte.
- Klappt es nicht, steht der Grund dabei: Anmeldung abgelehnt, Freigabe gibt es nicht, Benutzer
  darf nicht schreiben, kein Platz mehr oder NAS nicht erreichbar.

## 0.9.0 (24.12.2026)

### Neu

- Für den Außensensor über Bluetooth (MiThermometer) lässt sich einstellen, ab wann ein Ausfall
  gemeldet wird: Unter „Hardware“ > „Außensensor über Bluetooth“ steht „Ausfall melden nach“,
  von 1 Minute bis 24 Stunden. Ändern darf das nur ein Admin, und es gilt sofort, ohne Neustart.
  Ohne Änderung bleibt es bei 2 Minuten wie bisher.
- Die Zeit verschiebt nur die Meldung. Mit den letzten Werten des Thermometers regelt ReifeOS
  weiterhin höchstens 2 Minuten weiter; danach bleiben die Außenwerte leer, bis es wieder sendet.
- Nach einem Neustart wartet ReifeOS genauso lange auf das erste Signal, mindestens 2 Minuten.

## 0.8.2 (24.12.2026)

### Behoben

- Nach dem Klick auf „Auf … aktualisieren“ zeigt die Seite „System“ gleich „Update startet …“
  und danach die Schritte, der Knopf verschwindet. Bisher blieb der Knopf stehen und die
  Schritte kamen erst, wenn man die Seite verlassen hatte und zurückkam. Das passierte, wenn
  das letzte Update fehlgeschlagen war: Bis das neue Update seinen ersten Schritt meldet,
  vergehen ein paar Sekunden, und so lange galt noch das alte Ergebnis.
- Wirkt ab dem Update, das von 0.8.2 aus startet; beim Update auf 0.8.2 selbst zeigt die Seite
  noch das alte Verhalten.

## 0.8.1 (23.12.2026)

### Behoben

- Der Einrichtungs-Hotspot kommt jetzt auch auf einer Karte, die ohne WLAN beschrieben wurde.
  Raspberry Pi OS lässt das WLAN dort ausgeschaltet. ReifeOS hat es bisher nur eingeschaltet,
  wenn noch kein WLAN-Land gesetzt war, und das setzt der Raspberry Pi Imager oft schon. Jetzt
  schaltet ReifeOS das WLAN vor jedem Hotspot und jeder WLAN-Verbindung selbst ein, wenn es aus
  ist.

## 0.8.0 (23.12.2026)

### Neu

- Neue Versionen ohne neue SD-Karte: Unter „System“ > „Update“ steht, welche Version läuft und
  welche die neueste auf GitHub ist, mit dem, was darin neu ist. „Auf … aktualisieren“ spielt sie
  ein. Der Pi lädt die neue Version, während der Schrank weiterregelt, und hält die Regelung nur
  fürs Umschalten an (etwa ein bis zwei Minuten, die Relais sind solange aus). Danach lädt die
  Seite von selbst neu.
- Vor dem Umschalten sichert das Update die Datenbank. Startet die neue Version nicht sauber,
  geht der Pi von selbst zurück auf die bisherige Version und die gesicherte Datenbank. Unter
  „Ereignisse“ steht dann, warum.
- Einmal am Tag sieht ReifeOS selbst nach einer neuen Version und meldet sie als Ereignis
  „Neue ReifeOS-Version“, auf Wunsch auch als Benachrichtigung. Abschalten lässt sich das in
  `/etc/reifeos/reifeos.toml` mit `[update]` `check = false`.
- Auf dem Pi geht es auch ohne Browser: `sudo reifeos update install` spielt die neueste Version
  ein, `reifeos update status` zeigt, wie das letzte Update lief.
- Jede Version erscheint auf GitHub als Release mit dem fertigen SD-Karten-Image und der Datei für
  den Raspberry Pi Imager. Die Imager-Datei herunterladen und doppelklicken genügt, der Imager
  lädt das Image dann selbst.

### Geändert

- ReifeOS liegt jetzt unter `/opt/reifeos/versions/<Version>`, `/opt/reifeos/current` zeigt auf
  die laufende. Die bisherige Version bleibt für den Rückfall liegen. Das erste Aufspielen von
  0.8.0 stellt das von selbst um.

## 0.7.2 (23.12.2026)

### Behoben

- Ein neues Bild der Timelapse steht sofort auf der Seite, wenn die Aufnahme fertig ist. Bisher
  konnte es bis zu einer Minute dauern, weil das Licht schon ausging, bevor das Bild gespeichert
  war. Auch der Grund, wenn ein Bild nicht geklappt hat, erscheint jetzt gleich.

## 0.7.1 (23.12.2026)

### Behoben

- Die Liste unter „Reifeprogramme“ > „Reifeprotokolle“ zeigt ein Programm auch dann sofort, wenn
  es genau beim Öffnen der Seite startet. Bisher fehlte es manchmal, bis du die Seite neu geladen
  hast.
- „Abmelden“ führt immer zur normalen Anmeldung. Gelegentlich merkte sich ReifeOS dabei die
  letzte Seite und öffnete sie nach dem nächsten Anmelden wieder.

## 0.7.0 (23.12.2026)

### Neu

- Ohne Netz öffnet ReifeOS einen Hotspot. Beim ersten Start (noch kein Passwort) heißt er
  „ReifeOS-Einrichtung“ und hat kein Passwort. Er kommt, wenn der Pi 90 Sekunden lang kein
  Netz findet, zum Beispiel weil auf der SD-Karte noch kein WLAN steht.
- Wer sich mit dem Handy in diesen Hotspot einwählt, landet von selbst bei ReifeOS, wie in einem
  Hotel-WLAN. Dort legst du das Passwort fest, dann führt ein Assistent durch Notfall-Hotspot und
  WLAN und nennt am Ende die Adresse, unter der ReifeOS im WLAN zu finden ist.
- Ist ein Passwort gesetzt, kommt der offene Hotspot nicht wieder. Dann öffnet ReifeOS nach
  10 Minuten ohne Netz den Notfall-Hotspot, den du im Assistenten oder unter „System“ einrichtest
  (mit Passwort). Ohne eingerichteten Notfall-Hotspot wartet der Pi einfach auf sein WLAN.
- Ist 5 Minuten lang niemand im Hotspot und kennt der Pi ein WLAN, versucht er es wieder. So kommt
  er von selbst zurück, wenn nach einem Stromausfall der Router länger braucht als der Pi.
- Im Hotspot führt jetzt auch http://10.42.0.1 (ohne :8080) zu ReifeOS.
- Abschalten lässt sich das alles in `/etc/reifeos/reifeos.toml` mit `[network]`
  `auto_hotspot = false`.

## 0.6.1 (23.12.2026)

### Behoben

- „System“ > „Beschreibung der API“ öffnet sich jetzt in einem eigenen Fenster. Oben auf der
  Seite steht „Zurück zu ReifeOS“, damit du auch in der App vom Home-Bildschirm wieder
  zurückkommst.

## 0.6.0 (23.12.2026)

### Neu

- Mehrere Benutzer mit drei Rollen: Ein Viewer sieht nur zu, ein User bedient den Schrank
  (Regelung, Sollwerte, Programme, Licht, Tara, Timelapse), ein Admin darf zusätzlich System,
  Hardware, Benachrichtigungen und Benutzer verwalten. Anlegen, ändern und löschen kann sie ein
  Admin unter „Benutzer“.
- Dein bisheriges Passwort gilt weiter. Es gehört jetzt zum Benutzer „admin“, den du umbenennen
  kannst. Solange es nur diesen einen gibt, fragt die Anmeldung wie bisher nur nach dem
  Passwort. Ab dem zweiten fragt sie auch nach dem Benutzernamen.
- Eine neue Rolle gilt sofort, auch wenn der Benutzer gerade angemeldet ist. Wer gelöscht wird
  oder von einem Admin ein neues Passwort bekommt, ist sofort überall abgemeldet.
- Das Display am Schrank hat mit den Benutzern nichts zu tun und lässt sich bedienen wie bisher.

### Geändert

- Das eigene Passwort änderst du jetzt unter „Mein Konto“ statt unter „System“. Dorthin kommst du
  über deinen Namen unten in der Seitenleiste, am Handy unter „Mehr“.

## 0.5.1 (23.12.2026)

### Behoben

- Übersicht: Die Kästchen für die Waagen und den Kernfühler im Schrank stehen jetzt alle auf
  gleicher Höhe.

## 0.5.0 (23.12.2026)

### Neu

- Timelapse der Reifung: ReifeOS macht in festen Abständen ein Bild mit der Webcam und
  schaltet dafür kurz das Licht an. Einstellen und starten unter „Webcam“ > „Timelapse“. Wie
  oft, wählst du selbst, von alle 5 Minuten bis einmal am Tag. War das Licht schon an, bleibt
  es an.
- Aus den Bildern wird ein Video zum Speichern oder Teilen, auf Wunsch mit Tag und Uhrzeit im
  Bild. Es entsteht im Browser, der Pi hat damit keine Arbeit. Über HTTPS dauert das nur
  Sekunden, sonst so lange, wie das Video läuft.
- „Jedes Reifeprogramm aufnehmen“ startet und beendet die Aufnahme von selbst mit dem Programm.
- Liefert die Webcam kein Bild oder wird der Platz auf der SD-Karte knapp, meldet ReifeOS das,
  auf Wunsch auch als Nachricht (unter „Benachrichtigungen“ das Ereignis „Timelapse ohne neues
  Bild“).

## 0.4.0 (23.12.2026)

### Neu

- Reifeprogramme lassen sich als ReifeOS-Datei exportieren und wieder importieren, zum
  Aufheben, Weitergeben oder für einen zweiten Schrank. Anders als in der CSV-Datei bleibt
  darin alles erhalten: Name, Beschreibung, Notizen und genaue Lüfterzeiten.
- „Exportieren“ fragt jetzt, ob es eine ReifeOS-Datei oder eine CSV-Datei für Pi-Ager werden
  soll. „Importieren“ nimmt beide und erkennt selbst, welche es ist.
- Gibt es den Namen aus einer ReifeOS-Datei schon, bekommt das importierte Programm den Zusatz
  „(importiert)“. Passt etwas in der Datei nicht, sagt ReifeOS, in welcher Phase und welchem
  Feld.

## 0.3.0 (23.12.2026)

### Neu

- Reifeprotokoll als PDF: Zu jedem Reifeprozess gibt es unter „Reifeprogramme“ >
  „Reifeprotokolle“ eine Datei zum Speichern oder Ausdrucken. Darin stehen Beginn und Ende,
  alle Phasen mit Soll- und Istwerten, der Verlauf als Diagramme, Gewicht und Verlust, wie oft
  und wie lange jedes Gerät lief, und die Ereignisse.
- Läuft das Programm noch, ist das Protokoll ein Zwischenstand. Auf Wunsch hängt ReifeOS jede
  einzelne Schaltung mit Uhrzeit an.
- Protokolle gibt es für alle Programme, die mit ReifeOS gelaufen sind. Pi-Ager hat nicht
  gespeichert, wann ein Programm lief.

## 0.2.1 (23.12.2026)

### Geändert

- Der Stromsensor am Kompressor hat unter „Hardware“ seine eigene Kachel und steht nicht mehr
  bei den Fleischfühlern. Sie zeigt auch, wie viel Strom er gerade misst.

## 0.2.0 (23.12.2026)

### Neu

- Browser-Push: ReifeOS schickt Nachrichten direkt aufs Handy oder den Computer, auch wenn die
  App dort gerade zu ist. Ein Konto oder eine weitere App braucht es nicht. Einschalten auf
  jedem Gerät einmal unter „Benachrichtigungen“ > „Browser-Push“, dann unten ankreuzen, welche
  Ereignisse dorthin gehen. Ein Tippen auf die Nachricht öffnet die Ereignisse.
- Das geht nur über HTTPS (also über deinen Reverse-Proxy), auf iPhone und iPad nur in der App
  vom Home-Bildschirm. Wo es nicht geht, sagt ReifeOS, was fehlt.
- Ein eingerichteter Kanal, der noch kein Ereignis bekommt, weist jetzt darauf hin.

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
