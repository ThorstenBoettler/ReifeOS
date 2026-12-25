# Logging in and finding your way

## Opening ReifeOS

Your phone or computer must be in the same network as the cabinet. Then open this in the
browser:

```text
http://reifeos.local:8080
```

`reifeos` is the name of the Pi. If it got another one during the installation, use that instead
of `reifeos` in the address. Some Android phones do not know addresses with `.local`. Then use
the numeric address your router shows, for example `http://192.168.178.57:8080`. If the cabinet
has a display, the address is also there under “Mehr” (more), with a QR code to scan.

## Logging in

If there is only one user, ReifeOS only asks for the password. From the second user on it also
asks for the user name, upper and lower case do not matter. The login lasts 30 days and is
extended every time you open ReifeOS.

After five wrong passwords in a row you have to wait one minute, and after each further one
twice as long, 15 minutes at most. Forgot the password? An admin gives you a new one under
“Users”. If it is the only admin's password, reset it [on the Pi
itself](../admin/hilfe.md#forgotten-password).

## The pages

On a computer all pages are in the side bar on the left. On a phone the most important ones are
at the bottom and the rest is under “More”. The bell at the top right leads to the events.

![ReifeOS on a phone: overview, history, a curing program and “More”](../bilder/handy.webp)

| Page | What for |
| --- | --- |
| [Overview](uebersicht.md) | The cabinet at a glance |
| [History](verlauf.md) | Charts from the last hour up to 30 days |
| [Curing programs](reifeprogramme.md) | Programs and curing reports |
| [Scales](waagen.md) | Weight and target weight |
| [Webcam](webcam.md) | Live picture and timelapse |
| [Events](ereignisse.md) | What has happened |
| [Control](regelung.md) | All settings of the control (users and admins) |

Only admins see “Hardware”, “Notifications”, “System” and “Users”. They are in the [second part
of the manual](../README.md#for-admins).

## As an app on the phone

You can put ReifeOS on the Home Screen like an app:

- **iPhone and iPad:** in Safari “Share”, then “Add to Home Screen”.
- **Android:** in Chrome, in the menu with the three dots, “Add to Home screen” or “Install
  app”.

It only runs as a real app, without the address bar and with messages to the device, if ReifeOS
is opened at an https address. How to get one is described in [Access from
outside](../admin/fernzugriff.md).

## Light, dark and language

At the bottom left on a computer, under “More” on a phone:

- **Appearance:** light, dark or automatic. Automatic follows the device.
- **Language:** German, English and every language an admin has added. The choice is for this
  browser. Which language the notifications use is set by an admin under
  [System](../admin/system.md#languages).

## My account

A click on your own name (at the bottom left, on a phone under “More”) opens “My account”. It
shows your role, and there you change your own password. This logs you out in your other
browsers, but not in this one.

## The manual in ReifeOS

This manual is built into ReifeOS. On a computer “User manual” is at the bottom left of the side
bar, on a phone under “More”. There it fits the installed version and works without internet,
for example in the hotspot of the Pi. It appears in German if the interface is in German, and in
English otherwise.

## What's new

The version number at the bottom left, on a phone the entry “What's new” under “More”, shows
what has changed from version to version.
