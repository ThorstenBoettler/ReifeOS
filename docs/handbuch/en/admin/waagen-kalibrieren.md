# Calibrating the scales

A load cell only gives a number. When calibrating, ReifeOS learns how many grams are behind it.
You have to do this once, and again if the scale was rebuilt or shows wrong values.

You need a weight whose mass you know exactly. A pack of sugar, checked on the kitchen scale,
will do. It gets most exact if it is about as heavy as what will hang there later.

<img src="../bilder/waage-kalibrieren.webp" alt="The wizard for calibrating" width="420">

1. On the page “Scales” press “Calibrate” at the scale. Unload the scale, only the hook stays on
   it, and press “Measure empty”.
2. Hang on the known weight, enter its mass in grams and press “Measure with weight”.
3. Take the weight off again and press “Tare”.

Each measurement takes a few seconds. The cabinet should stand still meanwhile.

Afterwards hang the weight on once more to check. Because of the averaging, the display needs up
to three minutes until it is quite right.

**Taking it over from Pi-Ager:** the [import](umstieg-von-pi-ager.md) brings the calibration
along. By hand you do it with “Enter values” and the “reference unit” and “offset” from Pi-Ager.

**Only the zero point is off?** Then [tare](../nutzer/waagen.md#hanging-up-a-new-piece) is
enough, and a user may do that too.
