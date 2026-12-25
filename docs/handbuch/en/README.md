# User manual

ReifeOS controls a home-built curing cabinet: it holds temperature and humidity, runs curing
programs, weighs the meat, records everything and gets in touch when something is wrong. You
operate it in the browser, on a computer or a phone, and with the display at the cabinet.

The manual has two parts. The first is for everyone who works with the cabinet. The second is
for the person who sets it up and looks after it.

![The overview on a computer](bilder/uebersicht.webp)

## For users

| Chapter | What it is about |
| --- | --- |
| [Logging in and finding your way](nutzer/anmelden.md) | Address, login, pages, ReifeOS as an app on the phone, language, changing the password |
| [Overview](nutzer/uebersicht.md) | Reading measurements and devices, changing setpoints, stopping and starting |
| [History](nutzer/verlauf.md) | Reading the charts and zooming in |
| [Curing programs and curing reports](nutzer/reifeprogramme.md) | Creating, starting, changing and sharing programs, and the report as a PDF |
| [Scales and target weight](nutzer/waagen.md) | Following the weight loss, target weight with a date, tare |
| [Webcam and timelapse](nutzer/webcam.md) | Live picture, light, timelapse of the curing |
| [Events](nutzer/ereignisse.md) | Looking at alarms and messages and ticking them off |
| [Control](nutzer/regelung.md) | Modes, fans, switching points, light, defrosting, limits |
| [Display at the cabinet](nutzer/display.md) | Operating it without a phone |

## For admins

| Chapter | What it is about |
| --- | --- |
| [Installation](admin/installation.md) | Writing the SD card (Windows, macOS, Linux), first start, WLAN, first settings |
| [Hardware](admin/hardware.md) | Connections, installed components, probes, door switch, display, demo mode |
| [Calibrating the scales](admin/waagen-kalibrieren.md) | With a known weight, in three steps |
| [Notifications](admin/benachrichtigungen.md) | Browser push, email, Pushover, Telegram, WhatsApp, MQTT and buzzer |
| [System](admin/system.md) | WLAN, hotspot, time, languages, restart |
| [Backup](admin/backup.md) | Saving to a NAS, automatically or by hand, and restoring |
| [Updates](admin/updates.md) | Installing new versions in the browser |
| [Users and roles](admin/benutzer.md) | Who may log in and what they may do |
| [Access from outside](admin/fernzugriff.md) | HTTPS through a reverse proxy |
| [Moving from Pi-Ager](admin/umstieg-von-pi-ager.md) | Taking programs, settings and history along |
| [Troubleshooting](admin/hilfe.md) | Forgotten password, not reachable, safe state, finding the cause |

## Who may do what

Every user has a role. ReifeOS does not even show what your own role may not do.

| Role | What it may do |
| --- | --- |
| **Viewer** | Watch: overview, history, programs, reports, scales, webcam, events |
| **User** | Also operate the cabinet: stopping and starting, control and setpoints, curing programs, light, tare, target weight, timelapse, ticking off events |
| **Admin** | Everything, also hardware, notifications, system, backup, updates and users |

As long as there is only one user, that user is an admin. The display at the cabinet asks for no
user: whoever stands in front of it can operate it.

## Two things first

- **Your cabinet, your responsibility.** ReifeOS controls and reports, but it does not replace a
  look into the cabinet. Your recipe tells you which temperature, humidity and time a piece
  needs. The values in the pictures are examples, not a recommendation.
- **Mains voltage.** Cooler, heater and fans run on mains voltage. Leave work on them to someone
  who has learned it.

How ReifeOS works inside is not described here but in the [documentation of the
project](../../../README.md) (in German).
