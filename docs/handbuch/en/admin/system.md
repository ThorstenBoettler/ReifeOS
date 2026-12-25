# System

The page “System” takes care of the Pi itself. Two subjects have chapters of their own:
[Backup](backup.md) and [Updates](updates.md).

## WLAN and hotspot

<img src="../bilder/wlan.webp" alt="WLAN and hotspot" width="620">

**Changing the WLAN:** “Search for WLANs”, tap one, enter the password, “Connect”. The Pi
switches one second later, and the page loses its connection for a moment. If the new WLAN does
not work within 45 seconds, the Pi goes back to the old one. So a wrong password does not lock
you out.

**Hotspot:** this is a WLAN of the Pi's own, for when you are away from home or as a last
resort. Here you set its name and password. If the Pi finds no network for ten minutes, it
switches the hotspot on by itself. Then connect your phone to it and open `http://10.42.0.1`.
When nobody has been connected for five minutes, the Pi tries its WLAN again.

While the hotspot is on, the Pi is not in the normal WLAN. Backups to a NAS and messages do not
work then.

A **network cable** works without any setting if the Pi has a socket for it.

## Time

The Pi has no clock with a battery. It gets the time from the internet. Without internet, for
example in the hotspot, “Set the clock from this device” sets it from your phone. You choose the
time zone from the list.

The control itself does not depend on the time. Only “Daily from a time” for the light, the
history and the automatic backup need the right one.

## Languages

- **System language:** the language of the notifications and the log. Apart from that, every
  browser chooses the language of the interface for itself.
- **More languages:** besides German and English, any language works for which you upload a
  language file. Choose the language, “Download template”, translate the texts, by hand or with
  an AI, and upload the file. What is still missing appears in English, and “Missing texts” lets
  you add it later. The details are in the [description of the language
  file](../../../sprachdatei.md) (in German).

This manual is available in German and English. The display at the cabinet is in German only.

## Restart and shutdown

- **Restart** takes about a minute. All devices are off meanwhile. A running curing program goes
  on afterwards.
- **Shut down** before you disconnect the power, otherwise the SD card may be damaged. After
  that nothing is controlled until someone switches the power off and on again.

## About ReifeOS

Version, running time and the description of the interface for programs (API), for everyone who
wants to connect ReifeOS with programs of their own.
