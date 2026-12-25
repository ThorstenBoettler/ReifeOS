# Notifications

ReifeOS gets in touch when something is wrong or done. Without a channel this only appears under
[Events](../nutzer/ereignisse.md).

![Channels and which events go where](../bilder/benachrichtigungen.webp)

## How it works

1. At the top, under “Channels”, **set up** a way.
2. **“Send test”** and see whether the message arrives.
3. At the bottom, under **“Which events go where”**, tick what this channel gets, and save.
   Without a tick nothing arrives.

Passwords and keys stay on the Pi. The page does not show them again.

## The channels

| Channel | What you need |
| --- | --- |
| **Browser push** | Messages straight to a phone or computer, without an account. Needs an https address, see below. |
| **Email** | The outgoing mail server of your provider, user name and password, up to ten recipients |
| **Pushover** | User key and API token from [pushover.net](https://pushover.net) |
| **Telegram** | A bot of your own (from @BotFather) and the ID of the chat |
| **WhatsApp** | A server of your own with [OpenWA](https://github.com/rmyndharis/OpenWA) |
| **MQTT** | A broker, for example for ioBroker or Home Assistant |

<img src="../bilder/email.webp" alt="Setting up email" width="380">

**Email:** many providers ask for a separate app password for other programs. If logging in with
the normal password does not work, look for that there.

**Browser push:** you switch on each device on the device itself, with “Set up” and “Switch on
here”. Two conditions come from the browser and cannot be avoided:

- ReifeOS must be opened at an https address, see [Access from outside](fernzugriff.md).
- On iPhone and iPad it only works in the app from the Home Screen.

**MQTT** gets all measurements and all events, whatever is ticked. The topics are named as in
Pi-Ager, so whatever you already have goes on working.

## What is worth a message

For a start, the alarms and the power are enough:

- temperature too low, temperature too high,
- sensor failed, all off (safe state),
- compressor does not start (only with a current sensor),
- power failure and UPS battery low (only with a UPS),
- backup failed.

And if you like: next phase, curing program finished, target weight reached, new ReifeOS
version.

If the power or the internet fails completely, the Pi can no longer send anything. If you want
to know even then, watch the Pi from outside, for example over MQTT (`…/status/online`).

## Buzzer

A buzzer at the cabinet can beep at any event, with a beep sequence of your choice. “short” and
“long” are there already, and you can add your own under “Beep sequences of the buzzer”.

## Language

The messages come in the system language. You set it under [System](system.md#languages).
