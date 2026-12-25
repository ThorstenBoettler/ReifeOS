# Updates

New versions come over the internet straight to the Pi, without a new SD card.

<img src="../bilder/update.webp" alt="An update is ready" width="620">

ReifeOS looks once a day. With “New ReifeOS version” under
[Notifications](benachrichtigungen.md) you get a message about it. By hand you do it with “Look
for updates”.

## Installing

1. Read what is new under “System” > “Update”.
2. “Update to …” and confirm.
3. Wait. In the end the page reloads by itself.

Downloading and preparing takes a few minutes, and the control keeps running. It only pauses for
one to two minutes while switching over, and all devices are off for that time. A running curing
program goes on afterwards.

**If something goes wrong,** the Pi goes back to the old version by itself, with the data from
before the update. Under “Events” you then find “Update rolled back” and the reason.

Still, a [backup](backup.md) before an update is never a mistake.

## On the Pi

If you prefer SSH, or have no internet at the cabinet:

```sh
reifeos update check                    # what is the newest version?
sudo reifeos update install             # install it and watch
sudo reifeos update install --file reifeos-<version>-update.tar.gz   # from a file, without internet
```

The file for the last command is with every [version on
GitHub](https://github.com/ThorstenBoettler/ReifeOS/releases) under “Assets”.

Updates for the operating system of the Pi are not part of this. They come as on any Raspberry
Pi with `sudo apt update && sudo apt full-upgrade`, best while the cabinet is empty.
