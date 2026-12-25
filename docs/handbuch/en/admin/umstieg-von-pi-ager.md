# Moving from Pi-Ager

ReifeOS takes over curing programs, settings, calibrations and the whole history from Pi-Ager.
The hardware stays as it is, only the old climate sensors DHT11, DHT22 and SHT75 are not
supported by ReifeOS. This is best done with an **empty cabinet**, or on a day when you are
around.

**Take a second SD card.** The card with Pi-Ager stays unchanged and is your way back.

ReifeOS leaves out the access data (email, Pushover, Telegram, MQTT) on purpose. You enter those
again.

This chapter needs SSH, that is, the command line. `<user>` and `<pi-ager>` stand for your user
name and the name of the Pi.

## 1. Get a copy of the Pi-Ager database

Pi-Ager can keep running meanwhile. On the computer:

```sh
ssh -t <user>@<pi-ager>.local 'sudo sqlite3 /var/www/config/pi-ager.sqlite3 ".backup /tmp/copy.sqlite3" && sudo chmod 644 /tmp/copy.sqlite3'
scp <user>@<pi-ager>.local:/tmp/copy.sqlite3 pi-ager.sqlite3
ssh -t <user>@<pi-ager>.local 'sudo rm /tmp/copy.sqlite3'
```

The file contains your access data from Pi-Ager. Please do not pass it on.

On Windows, `ssh` and `scp` work the same way in PowerShell.

## 2. Put ReifeOS on the second card

As described under [Installation](installation.md), with SSH switched on. Then switch the Pi
off, swap the cards and switch it on. Do not set anything yet, not even a password.

## 3. Import

Put the copy on the Pi and log in there:

```sh
scp pi-ager.sqlite3 <user>@reifeos.local:/tmp/pi-ager.sqlite3
ssh -t <user>@reifeos.local
```

Go on on the Pi:

```sh
sudo systemctl stop reifeos
sudo sh -c 'rm -f /var/lib/reifeos/reifeos.sqlite3*'      # only on the fresh card: remove the empty database
sudo chown reifeos /tmp/pi-ager.sqlite3
sudo -u reifeos reifeos import-piager /tmp/pi-ager.sqlite3
sudo rm /tmp/pi-ager.sqlite3
sudo systemctl start reifeos
```

The import says what it has taken over. A history of several years can take a few minutes.

If a curing program was running in Pi-Ager, ReifeOS goes on in the same phase and hour.

## 4. Have a look

1. Open `http://reifeos.local:8080` and set the password.
2. Enter the installed parts under [Hardware](hardware.md#installed-components). They are not in
   the database of Pi-Ager.
3. Under [Control](../nutzer/regelung.md), compare the values with those in Pi-Ager.
4. Watch the [overview](../nutzer/uebersicht.md) for an hour: are the measurements right? Do the
   devices switch as they should?
5. Set up [notifications](benachrichtigungen.md) and [backup](backup.md).

In the first days a daily look into history and events is worth it.

## Back to Pi-Ager

Shut ReifeOS down under “System”, disconnect the power, put in the old card and switch the power
on. Pi-Ager goes on with its old settings. The time in between is missing in its history.
