# Webcam and timelapse

## Live picture

<img src="../bilder/webcam.webp" alt="The live picture of the webcam" width="640">

When you open the page, ReifeOS takes a picture (the one in this example is drawn). “New
picture” gets the next one, “A new picture every 30 seconds” does that by itself, and “Save
picture” puts it on your device.

Below you switch the **light** in the cabinet. “Light on” leaves it on until you choose “Back to
the timer”. Then the settings under [Control](regelung.md#light-and-uv-light) apply again.

## Timelapse

A timelapse shows the curing in fast motion: ReifeOS takes a picture at regular intervals and
briefly turns on the light for it. The pictures become a video.

![A running timelapse and the list of all recordings](../bilder/timelapse.webp)

**Recording:** choose the interval under “A picture”, enter a name and press “Start recording”.
If a curing program is running, the recording ends with it, otherwise it runs until you stop it.
With “Record every program” it starts and ends by itself from then on.

One picture per hour is enough for a curing over weeks: 28 days make 672 pictures and a good
half minute of video. Very short intervals wear out the relay for the light for no good reason.

**Watching and saving:** “Watch” plays the pictures at three speeds. “Make video” turns them
into a video file to save or share, with day and time in the picture if you like. Your device
does that work, not the Pi. The page must stay open meanwhile. It is much faster at an https
address than over http.

**Keeping:** the pictures are only on the SD card and in no backup. Save what you want to keep
as a video. If less than 1 GB is free on the card, the recording pauses.
