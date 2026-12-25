# Installation

From the empty SD card to the running cabinet. You need no Linux command for it.

## What you need

- **Raspberry Pi Zero 2 W.** This is what ReifeOS is built for. It also runs on a Raspberry Pi
  4.
- **SD card** of 16 GB or more, preferably a good brand: it is written to around the clock.
- **Power supply** that fits the Pi.
- **Climate sensor and relays,** connected as described under
  [Hardware](hardware.md#connections). If you have a cabinet with Pi-Ager, you do not have to
  rebuild anything. The only exception: ReifeOS does not support the old climate sensors DHT11,
  DHT22 and SHT75.
- **Computer with an SD card reader,** Windows, macOS or Linux.

If the Pi has been running Pi-Ager so far, take a second card. With the old one you can go back
at any time. More about this in [Moving from Pi-Ager](umstieg-von-pi-ager.md).

## Writing the SD card

This is done with the Raspberry Pi Imager. A small file from the release tells it where ReifeOS
is. It downloads the image itself.

### 1. Install the Imager

Install the [Raspberry Pi Imager](https://www.raspberrypi.com/software/), version 2 or newer. On
Windows it needs Windows 10 (from version 1703) or Windows 11.

### 2. Download the file from ReifeOS

On the [page of the newest
version](https://github.com/ThorstenBoettler/ReifeOS/releases/latest), under “Assets”, download
only this one file:

```text
reifeos-<version>-raspios-arm64.rpi-imager-manifest
```

You do not need the image next to it (`.img.xz`, more than 500 MB).

### 3. Double-click the file

The Imager opens with ReifeOS in its list of operating systems. **On Windows this works just as
on macOS and Linux:** the Imager registers the file extension when it is installed.

If nothing opens, or the computer asks for a program, start the Imager by hand and show it the
file:

1. open “App Options” at the bottom left,
2. at “Content Repository” choose “Edit”,
3. choose “Use custom file” and pick the downloaded file,
4. “Apply & Restart”.

### 4. Settings and writing

1. Choose your Pi as the device, ReifeOS as the operating system and the SD card as the storage.
   **Everything on the card is deleted.** Please look closely that it is the right one.
2. Under “Customisation” enter:

   | Field | Value |
   | --- | --- |
   | Hostname | As you like. Without one the Pi is called `reifeos`. |
   | Localisation | Your time zone, for example `Europe/London` |
   | User | Name and password for the Pi itself, **not** `reifeos`. The service needs that name. |
   | Wi-Fi | Name and password of your WLAN and your country, for example `GB`. You can also leave it empty, see [below](#without-wlan-the-setup-hotspot). |
   | Remote access | Switching on SSH is handy for [troubleshooting](hilfe.md), but not necessary |
   | Interfaces | **Switch nothing on.** ReifeOS sets up I2C, SPI and the serial port itself. If you switch I2C on by hand, it gets in the way of the relay for the heater. |

3. “Write” and confirm. The Imager downloads the image, writes it and checks it. This takes a
   few minutes.

The Zero 2 W only supports WLAN at 2.4 GHz.

## First start

1. Put the card into the Pi and switch the power on. The first start takes a few minutes.
2. Open `http://reifeos.local:8080` in the browser, with your hostname instead of `reifeos` if
   you have chosen one.
3. Set a password of at least 8 characters. It belongs to the first user, the admin.

If the browser does not find the address, [this list](hilfe.md#reifeos-cannot-be-reached) helps.

## Without WLAN: the setup hotspot

If the Pi got no WLAN, it opens one of its own after about 90 seconds. Then you can do the whole
setup with your phone:

1. Connect the phone to the WLAN **ReifeOS-Einrichtung** (German for “ReifeOS setup”), it has no
   password. If the phone says “no internet”, stay connected anyway.
2. ReifeOS usually opens by itself, like the login page in a hotel. If not, open
   `http://10.42.0.1` in the browser.
3. Set a password, then the assistant leads you through the rest.

![The setup on a phone: password, emergency hotspot, WLAN, done](../bilder/einrichtung.webp)

The **emergency hotspot** is a second WLAN with a password of its own. It comes up by itself
later when the Pi finds no network for ten minutes, for example after you got a new router. It
is worth setting up. The open setup hotspot no longer exists after the setup.

If the WLAN does not work, for example because of a typing error in the password, the setup
hotspot is back after about a minute.

## Setting up the cabinet

ReifeOS is running now but knows nothing about your cabinet yet. This order is the quickest:

1. **[Hardware](hardware.md#installed-components):** enter which sensors, probes and scales are
   installed, and also display and webcam.
2. **[Control](../nutzer/regelung.md#setting-up-for-the-first-time):** set it up with the
   defaults, adjust mode and setpoints, and go through light, UV light and limits.
3. **Trial run with an empty cabinet:** watch in the [overview](../nutzer/uebersicht.md) whether
   the devices switch as they should. Best for a whole day.
4. **[Calibrate the scales](waagen-kalibrieren.md),** if there are any.
5. **[Notifications](benachrichtigungen.md):** an alarm only helps if someone gets it.
6. **[Backup](backup.md)** to a NAS, if you have one.
7. **[Users](benutzer.md)** for everyone else who should look in or operate the cabinet.

## Without the ready-made image

ReifeOS can also be installed on an existing Raspberry Pi OS. This needs a computer with the
development tools and is described in the [guide for developers](../../../einrichtung.md) (in
German).
