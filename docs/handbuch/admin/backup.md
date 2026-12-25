# Backup

Eine SD-Karte hält nicht ewig. Ein Backup rettet Messwerte, Einstellungen, Programme, Benutzer
und Zugangsdaten auf eine Freigabe im Netz, zum Beispiel auf ein NAS. Der Schrank läuft dabei
weiter.

Bilder von Timelapses sind nicht im Backup. Was du davon behalten willst, speichere als Video.

## Einrichten

<img src="../bilder/backup.webp" alt="Die Einstellungen für das Backup" width="620">

1. **Art der Freigabe wählen.** SMB ist die normale Freigabe von Windows und den meisten NAS,
   mit Benutzer und Passwort. NFS kennt kein Passwort, dort erlaubt das NAS die Adresse des Pi.
2. **Freigabe** eintragen:
   - SMB: `//nas.local/backup`
   - NFS: `nas.local:/volume1/backup`
3. Bei SMB **Benutzer und Passwort** eines Benutzers auf dem NAS, der dort schreiben darf.
4. **Automatisch sichern** einschalten, zum Beispiel alle 7 Tage um 03:00 Uhr.
5. **Speichern.** ReifeOS probiert die Verbindung gleich aus und sagt, ob sie klappt.
6. Einmal **Backup jetzt** und auf dem NAS nachsehen.

„Automatische behalten“ sagt, wie viele automatische Backups liegen bleiben, ältere löscht der
Pi. Von Hand erstellte bleiben immer liegen.

Im Backup stehen auch die Zugangsdaten für E-Mail und Co. Die Freigabe sollte deshalb nicht für
alle im Netz lesbar sein.

Damit du es merkst, wenn ein Backup nicht klappt: „Backup gescheitert“ unter
[Benachrichtigungen](benachrichtigungen.md) ankreuzen.

## Einspielen

Nach einem Kartentausch oder wenn etwas gründlich schiefgegangen ist:

1. Auf einer neuen Karte zuerst [ReifeOS installieren](installation.md) und ein Passwort
   festlegen. Es gilt nur bis zum Einspielen.
2. Unter „System“ > „Backup einspielen“ **Vom NAS auswählen** oder **Datei auswählen**. Für das
   NAS muss die Freigabe oben eingerichtet sein.
3. ReifeOS prüft das Backup und zeigt, was darin ist. Bis hierhin ändert sich nichts.

   <img src="../bilder/backup-einspielen.webp" alt="Ein geprüftes Backup vor dem Einspielen" width="620">

4. **Dieses Backup einspielen** und bestätigen. ReifeOS hält dafür ein bis zwei Minuten an.
5. Neu anmelden, mit Benutzer und Passwort **aus dem Backup**.

Alles, was seit dem Backup dazugekommen ist, ist danach weg. Startet ReifeOS mit dem Backup
nicht, kommt der Stand von vorher von selbst zurück.

Sind im Backup andere Komponenten eingetragen als auf dem Pi, fragt ReifeOS, ob auch sie
übernommen werden sollen. Bei einem Ersatz für denselben Schrank: ja.

Ein Backup aus einer neueren Version nimmt ReifeOS nicht an. Dann zuerst ein
[Update](updates.md) machen.

### Doch wieder zurück

Der Stand von vor dem Einspielen bleibt bis zum nächsten Einspielen auf dem Pi. Er lässt sich
per SSH zurückholen:

```sh
sudo systemctl stop reifeos
sudo -u reifeos reifeos restore undo
sudo systemctl start reifeos
```
