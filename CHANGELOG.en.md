# What's new

What changes in ReifeOS from version to version. The interface shows this file in English, and
[`CHANGELOG.md`](CHANGELOG.md) in German. Both have the same versions and the same entries.

## 1.0.0 (26.12.2026)

The first complete version of ReifeOS, with a user manual and technical documentation. Compared with
0.24.0 nothing changes in how you use it.

### Added since 0.1.0

- Installation with a ready-made SD card image. At the first start without a WLAN ReifeOS opens a
  hotspot and takes you through the setup (0.7.0, 0.8.0).
- Updates in the browser. If one fails, the old version comes back by itself (0.8.0).
- Automatic backups, also to a Windows share, and restoring them in the browser (0.10.0, 0.11.0,
  0.17.0).
- Several users with the roles viewer, user and admin (0.6.0).
- Curing report as a PDF and a file of its own for passing on curing programs (0.3.0, 0.4.0).
- Target weight for each scale, with the day on which it will probably be reached (0.19.0, 0.20.0).
- Timelapse of the curing and browser push to your phone (0.5.0, 0.2.0).
- Events, notifications and the curing report in English too, and more languages to upload (0.14.0
  to 0.16.0, 0.21.0).
- Demo mode for trying things out and the user manual in the interface, in German and English (0.22.0
  to 0.24.0).

## 0.24.0 (26.12.2026)

### New

- The user manual is now available in English too, with pictures of its own. ReifeOS shows it in the
  language of the interface: the German one in German, otherwise the English one.
- If you change the language while reading, you stay in the same chapter.

## 0.23.0 (26.12.2026)

### New

- ReifeOS has a user manual. It explains all functions with pictures, one part for users and one for
  admins, from the SD card to the curing report.
- The manual is built into ReifeOS: on the computer “User manual” is at the bottom left of the side
  bar, on the phone under “More”. It always fits the installed version and can be read without
  internet, in the hotspot of the Pi too. It is in German.

### Changed

- Every page now starts at its top, even if the one before was scrolled far down. “Back” in the
  browser takes you to the place where you were.

## 0.22.0 (25.12.2026)

### New

- “Hardware” has a demo mode to try things out and to show ReifeOS. ReifeOS then shows a simulated
  cabinet with a copy of your settings, programs and users. An admin can switch it on and off,
  ReifeOS restarts each time.
- The demo mode has data of its own: nothing simulated gets into your history, and it sends no
  notifications. Switching it off deletes all of it, and everything is as it was before.
- While it is on, the real cabinet is neither controlled nor watched, all devices in it are off. A
  notice at the top of every page says so. There are no backups and updates meanwhile.
- If ReifeOS runs with the simulator from its configuration, you switch to the real hardware in the
  same place. You no longer have to change the file on the Pi for that.

## 0.21.0 (25.12.2026)

### New

- ReifeOS can use more languages. Under “System” > “More languages” an admin downloads a template
  with all texts, fills in the translation, alone or with an AI, and uploads the file again. Then
  all users can choose the language next to German and English.
- The language applies to the interface, events, error messages and curing reports, and as the
  system language to notifications as well. The log of the service and “What's new” are in English
  then.
- When you upload a file, ReifeOS checks every text and names those that do not work. What is still
  missing is shown in English, also new texts after an update. “Missing texts” downloads a file with
  only these.
- More languages are part of the backup, and you can replace or delete them at any time.

### Fixed

- If a user gets a new role while their page is loading or has no connection, it shows the right
  buttons afterwards all the same. Until now they had to reload it.

## 0.20.0 (25.12.2026)

### New

- ReifeOS tells you when a target weight is reached, once for each target weight. The message goes
  to all channels that you already use for other events. You can change that under “Notifications”
  in the row “Target weight reached”, where you can also choose the buzzer.

### Changed

- A target weight only counts as reached once the next hour confirms it. So it does not count when
  somebody lifts the piece for a moment.

## 0.19.0 (25.12.2026)

### New

- You can enter a target weight for each scale, in grams or as a loss in percent. From the weights
  so far ReifeOS calculates on which day it will probably be reached, and between which days that
  is likely to be.
- Under “Scales” you see the way to the target as a bar and as a curve with the forecast, on the
  “Overview” the bar and the date, also on the phone.
- ReifeOS finds out by itself since when the piece hangs and what it weighed at the beginning. You
  can change the start weight. There is a date once the piece has been hanging for two days.
- If you hang another piece on the scale, ReifeOS notices and asks for a new target weight.

### Changed

- Scale 2 now has the same colour under “Scales” as in the history.

## 0.18.0 (25.12.2026)

### New

- The log of the service is now available in German and English. Until now it was a mix of both.
  This includes the system helper, updates and restoring a backup.

### Changed

- “Language of the messages” is now called “System language” and is under “System”. It applies to
  notifications and to the log, as soon as you choose it. Your choice so far is kept; if you choose
  nothing, everything is in German.
- What is already in the log stays as it is. Rare error texts from the system still come in
  English.

### Fixed

- “Warnings and errors only” in the log now also shows the warnings and errors of the system
  helper.

## 0.17.0 (25.12.2026)

### New

- You can now bring back a backup in the browser, under “System” > “Restore a backup”. You choose
  one of the backups on the NAS or a file from your device. This also works on a new Pi, for
  example when the SD card was broken.
- ReifeOS checks the backup first and shows what is in it: when it was made, who can log in with
  it, which measurements and which curing program. Nothing is replaced until you confirm. ReifeOS
  stops for one or two minutes for this.
- If ReifeOS does not run with the backup, the data from before comes back by itself.
- After restoring, everyone logs in again, with the user and password from the backup. Timelapses
  are not in any backup, the ones on the Pi stay.

## 0.16.0 (25.12.2026)

### New

- The curing report as a PDF now comes in the language the interface is set to, so also in English.
  This includes the name of the file and the reports of all earlier curing runs.
- The name, the description and the comments of a program are in the report just as you typed them.

## 0.15.0 (25.12.2026)

### New

- Notifications are now available in English too. You choose the language under “Notifications” >
  “Language of the messages”. It applies to every channel: email, Pushover, Telegram, WhatsApp,
  browser push and MQTT. If you choose nothing, they stay in German.
- When the interface is set to English, the error messages are in English too, for example for a
  wrong password, the WLAN, the backup and the update.

## 0.14.0 (25.12.2026)

### New

- When the interface is set to English, the events are now in English too. This includes all events
  from before the update, and the file from “As CSV”.
- Notifications, for example by email or push, still arrive in German. ReifeOS shows names you gave
  yourself and rare error texts from the system just as they are.

## 0.13.0 (25.12.2026)

### New

- “What's new” is now available in English too, with all versions so far. When the interface is set
  to English, you see the English text, with the dates written the English way.
- What an update brings is then in English too, under “System” > “Update”. This applies to updates
  that start from 0.13.0 or a newer version.

## 0.11.2 (25.12.2026)

### Fixed

- Before an update, “System” > “Update” now shows everything that is new since the version you are
  running, with a heading for each version. Until now it only showed what the very last version
  added; what was new in the versions in between was missing.

## 0.11.1 (25.12.2026)

### Changed

- ReifeOS only deletes old backups that were made automatically. Backups made by hand do not
  count and stay on the NAS until you delete them yourself.
- This also goes for all backups from before 0.11.0, because those were all made by hand.
- Under “System” > “Backup”, the number of backups to keep is now called “Automatic ones to keep”
  and sits next to the switch “Back up automatically”.

## 0.11.0 (25.12.2026)

### New

- Backups can now run by themselves: Under “System” > “Backup” there is the switch “Back up
  automatically”, with the number of days between backups (1 to 365) and the time of day.
  The suggestion is 7 days and 3 o'clock at night. Without the switch, everything stays as it was.
- The first automatic backup runs the next time this time of day comes round. The line below the
  switch says when that is.
- If the Pi was off at that time, it catches up about five minutes after the next start. If the
  backup does not work, for example because the NAS is off, you get the event “Backup failed” as
  before, and the next attempt follows a day later at the same time.
- You can tell automatic backups by their file name, which ends in `_auto.tar.gz`. The number to
  keep covers automatic backups and those made by hand together.

## 0.10.1 (24.12.2026)

### Changed

- Before every backup, ReifeOS now checks the connection to the share first: connect, write a small
  test file and delete it again. Only then is the backup file made. If something is wrong, you see
  the reason right away. Until now this only showed once the file had been packed completely.
- Under “System” > “Backup”, “Save” now checks the connection right away too and shows the result.
  The settings are saved in any case, even if the NAS is off at the moment.
- Both apply to SMB and to NFS.

### Fixed

- With NFS, you now get a clear message when the NAS cannot be found under its name or when the
  share is read-only.

## 0.10.0 (24.12.2026)

### New

- Backups can now also go to a share with a user and a password: Under “System” > “Backup” there is
  the kind “SMB (Windows share)” next to NFS. This is the usual share of Synology, QNAP, TrueNAS,
  FRITZ!Box and Windows. NFS itself has no passwords and stays as it was.
- The share is written like `//nas.local/backup`, with a folder after it if you like. The spellings
  of Windows (`\\nas\backup`) and of the Mac (`smb://nas/backup`) work too.
- The password is not kept in the database but with the other access data, which only the service
  may read. The page never shows it again. If you leave the field empty, the stored one stays.
- If it does not work, you see the reason: login refused, no such share, user may not write, no
  space left or NAS not reachable.

## 0.9.0 (24.12.2026)

### New

- For the outside sensor over Bluetooth (MiThermometer) you can now set when a failure is reported:
  Under “Hardware” > “Outside sensor over Bluetooth” there is “Report a failure after”, from
  1 minute to 24 hours. Only an admin can change it, and it applies at once, without a restart.
  If you change nothing, it stays at 2 minutes as before.
- This time only delays the report. ReifeOS still keeps controlling with the last values of the
  thermometer for at most 2 minutes; after that the outside values stay empty until it sends again.
- After a restart, ReifeOS waits just as long for the first signal, at least 2 minutes.

## 0.8.2 (24.12.2026)

### Fixed

- After a click on “Update to …”, the page “System” shows “Update starting …” right away and then
  the steps, and the button disappears. Until now the button stayed, and the steps only showed up
  after you had left the page and come back. This happened when the last update had failed: It takes
  a few seconds until the new update reports its first step, and until then the old result still
  counted.
- This works from the first update that starts from 0.8.2; during the update to 0.8.2 itself, the
  page still behaves the old way.

## 0.8.1 (23.12.2026)

### Fixed

- The setup hotspot now also comes up on a card that was written without a WLAN. Raspberry Pi OS
  leaves the WLAN switched off there. Until now ReifeOS only switched it on if no WLAN country was
  set yet, and the Raspberry Pi Imager often sets one already. Now ReifeOS switches the WLAN on
  itself before every hotspot and every WLAN connection if it is off.

## 0.8.0 (23.12.2026)

### New

- New versions without a new SD card: “System” > “Update” shows which version is running and which
  is the newest on GitHub, along with what is new in it. “Update to …” installs it. The Pi downloads
  the new version while the cabinet keeps running, and only pauses the control for switching over
  (about one to two minutes, with the relays off). After that the page reloads by itself.
- Before switching over, the update saves the database. If the new version does not start properly,
  the Pi goes back by itself to the previous version and the saved database. “Events” then says why.
- Once a day ReifeOS looks for a new version by itself and reports it as the event “New ReifeOS
  version”, as a notification too if you like. You can switch this off in
  `/etc/reifeos/reifeos.toml` with `[update]` `check = false`.
- It also works on the Pi without a browser: `sudo reifeos update install` installs the newest
  version, `reifeos update status` shows how the last update went.
- Every version is published on GitHub as a release with the finished SD card image and the file for
  the Raspberry Pi Imager. Just download the Imager file and double-click it, the Imager then
  downloads the image itself.

### Changed

- ReifeOS now lives in `/opt/reifeos/versions/<version>`, and `/opt/reifeos/current` points to the
  one that is running. The previous version stays in place as a fallback. Installing 0.8.0 for the
  first time changes this over by itself.

## 0.7.2 (23.12.2026)

### Fixed

- A new timelapse picture is on the page as soon as it has been taken. Until now this could take up
  to a minute, because the light went off before the picture was saved. If a picture did not work,
  the reason now shows up right away too.

## 0.7.1 (23.12.2026)

### Fixed

- The list under “Curing programs” > “Curing reports” now shows a program right away even if it
  starts at the very moment you open the page. Until now it was sometimes missing until you
  reloaded the page.
- “Log out” always leads to the normal login. Sometimes ReifeOS remembered the last page and opened
  it again after the next login.

## 0.7.0 (23.12.2026)

### New

- Without a network, ReifeOS opens a hotspot. At the first start (no password yet) it is called
  “ReifeOS-Einrichtung” (German for “ReifeOS setup”) and has no password. It comes up when the Pi
  finds no network for 90 seconds, for example because there is no WLAN on the SD card yet.
- When you join this hotspot with your phone, ReifeOS opens by itself, just like the login page of
  the WLAN in a hotel. There you set the password, then a wizard takes you through the emergency
  hotspot and the WLAN and finally tells you the address where you find ReifeOS in your WLAN.
- Once a password is set, the open hotspot does not come back. From then on, after 10 minutes
  without a network, ReifeOS opens the emergency hotspot that you set up in the wizard or under
  “System” (with a password). Without an emergency hotspot, the Pi simply waits for its WLAN.
- If nobody is in the hotspot for 5 minutes and the Pi knows a WLAN, it tries that again. So it
  comes back by itself when the router takes longer than the Pi after a power failure.
- In the hotspot, http://10.42.0.1 (without :8080) now leads to ReifeOS too.
- You can switch all of this off in `/etc/reifeos/reifeos.toml` with `[network]`
  `auto_hotspot = false`.

## 0.6.1 (23.12.2026)

### Fixed

- “System” > “API documentation” now opens in a window of its own. The bar at the top of that page
  leads back to ReifeOS, also in the app on the Home Screen.

## 0.6.0 (23.12.2026)

### New

- Several users with three roles: A viewer only watches, a user operates the cabinet (control,
  setpoints, programs, light, tare, timelapse), and an admin also manages system, hardware,
  notifications and users. An admin can add, change and delete them under “Users”.
- Your password so far still works. It now belongs to the user “admin”, which you can rename. As
  long as this is the only user, the login just asks for the password as before. From the second
  user on, it also asks for the user name.
- A new role applies at once, even while that user is logged in. Anyone who is deleted or gets a new
  password from an admin is logged out everywhere right away.
- The display at the cabinet has nothing to do with the users and works as before.

### Changed

- You now change your own password under “My account” instead of under “System”. You get there
  through your name at the bottom of the sidebar, or under “More” on a phone.

## 0.5.1 (23.12.2026)

### Fixed

- Overview: The boxes for the scales and the core probe in the cabinet are now all at the same
  height.

## 0.5.0 (23.12.2026)

### New

- Timelapse of the curing: ReifeOS takes a picture with the webcam at even intervals and briefly
  turns the light on for it. Set it up and start it under “Webcam” > “Timelapse”. You choose how
  often, from every 5 minutes to once a day. If the light was already on, it stays on.
- The pictures become a video to save or share, with the day and time in the picture if you like.
  The video is made in the browser, so the Pi has no work with it. Over HTTPS this only takes
  seconds, otherwise as long as the video plays.
- “Record every program” starts and ends the recording by itself together with the program.
- If the webcam delivers no picture or the SD card is running out of space, ReifeOS reports it, as a
  message too if you like (the event “Timelapse without a new picture” under “Notifications”).

## 0.4.0 (23.12.2026)

### New

- Curing programs can be exported as a ReifeOS file and imported again, to keep them, pass them on
  or use them in a second cabinet. Unlike the CSV file, it keeps everything: name, description,
  notes and exact fan times.
- “Export” now asks whether you want a ReifeOS file or a CSV file for Pi-Ager. “Import” takes both
  and recognizes by itself which one it is.
- If the name from a ReifeOS file already exists, the imported program gets “(imported)” added to
  its name. If something in the file is wrong, ReifeOS says in which phase and which field.

## 0.3.0 (23.12.2026)

### New

- Curing report as a PDF: For every curing run there is a file to save or print under “Curing
  programs” > “Curing reports”. It has the start and end, all phases with set and measured values,
  the course as charts, weight and weight loss, how often and how long each device ran, and the
  events.
- While the program is still running, the report shows the state so far. If you like, ReifeOS adds
  every single switching with its time.
- There are reports for all programs that ran with ReifeOS. Pi-Ager did not store when a program
  ran.

## 0.2.1 (23.12.2026)

### Changed

- The current sensor on the compressor now has its own tile under “Hardware” and is no longer listed
  with the meat probes. The tile also shows how much current it is measuring.

## 0.2.0 (23.12.2026)

### New

- Browser push: ReifeOS sends messages straight to your phone or computer, even while the app is
  closed there. You need no account and no other app. Switch it on once on each device under
  “Notifications” > “Browser push”, then tick below which events go there. A tap on the message
  opens the events.
- This only works over HTTPS (that is, through your reverse proxy), and on iPhone and iPad only in
  the app on the Home Screen. Where it does not work, ReifeOS says what is missing.
- A channel that is set up but does not get any event yet now points this out.

## 0.1.0 (23.12.2026)

The first version of ReifeOS, built on the logic of Pi-Ager 4.1.3.

### Interface

- Overview with the cabinet as a drawing: measurements, relays where they sit, scales, meat probes,
  the running curing program, start and stop.
- History of temperature, humidity, weight and meat probes with zoom, on the phone too. Every
  measurement has its own color and can be hidden on its own.
- Control with a bar for unsaved changes; setpoints can also be saved in the running phase of the
  program.
- Editor for curing programs, import and export as CSV like in Pi-Ager.
- Scales with tare and the calibration wizard.
- Hardware: change the installed components in the browser, humidity correction, probe types,
  switch, firmware for the Nextion display.
- “ReifeOS”, a firmware of our own for the display at the cabinet: large numbers, day of the program,
  control, QR code to the interface and warnings in red. You put it on the device under “Hardware” >
  “Display”; with “Classic Pi-Ager” the pages of Pi-Ager stay. Both firmwares are included for all
  models that Pi-Ager knows, so nobody has to look for a file.
- Notifications by email, Pushover, Telegram, WhatsApp (OpenWA) and MQTT.
- System: WLAN, hotspot, time, backup to an NFS share, password, restart.
- Events to acknowledge, as a CSV file, and the log of the service without SSH.
- Webcam with a light switch.
- Light, dark or like the device; German or English.
- Can be put on the phone as an app (over HTTPS also on Android as a real app).

### Control and hardware

- Climate control, timers, defrosting and compressor protection like Pi-Ager, checked in a
  comparison test against recorded Pi-Ager data.
- Climate sensors SHT3x, SHT85, SHT4x and AHT, MiThermometer over Bluetooth, meat probes and
  current sensor on the MCP3204, scales with HX711, Nextion display, webcam.
- Monitoring with limits, power failure (UPS), door switch and buzzer.

### Under the hood

- One service in Python instead of PHP and several scripts; only this service writes the database,
  so settings no longer get lost.
- A system helper does the few things that need root, instead of sudo for the web server.
- The log survives a restart, and if the whole Pi hangs, the hardware watchdog restarts it after
  15 seconds.
- Import of the Pi-Ager database with history, programs and settings.
- Also runs behind a reverse proxy with HTTPS (such as Nginx Proxy Manager); login lock and live
  values work there just like in the home network.
