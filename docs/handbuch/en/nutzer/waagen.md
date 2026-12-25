# Scales and target weight

ReifeOS can read one or two scales on which the meat hangs. So you see the weight loss without
opening the cabinet.

![Two scales with target weight and forecast](../bilder/waagen.webp)

For each scale you see the weight, how much lighter the piece has become, the history and, if
there is a target weight, the expected date.

## Hanging up a new piece

1. Unload the scale, only the hook stays on it.
2. Press “Tare” and confirm. Whatever hangs on the scale now counts as 0 g from then on.
3. Hang up the piece.
4. “Enter target weight”.

Do not tare while meat hangs on the scale: the weight loss would no longer be right.

## Target weight

<img src="../bilder/zielgewicht.webp" alt="The dialog for the target weight" width="380">

Enter the target as a weight in grams or as a loss in percent, for example 30 %. ReifeOS finds
the start weight in the history. If it is not right, you can change it.

From this ReifeOS calculates when the target is reached. Three things about it:

- **There is no date in the first two days.** In the beginning it is mostly the surface that
  dries, and that tells nothing yet.
- **The date is an estimate.** “Probably between …” shows the span it falls into in about four
  out of five cases. The closer the target, the more exact it is.
- **Taking a piece off for a moment does no harm.** But if the weight suddenly jumps, ReifeOS
  takes it for another piece. Then it asks for a new target weight.

You can get a message when the target is reached. An admin switches it on under
[Notifications](../admin/benachrichtigungen.md).

## The weight is not right?

If it says “not calibrated” at the top right, or the scale shows something else for a known
weight, an admin has to [calibrate it](../admin/waagen-kalibrieren.md).
