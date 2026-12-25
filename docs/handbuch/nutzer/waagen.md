# Waagen und Zielgewicht

ReifeOS kann eine oder zwei Waagen ablesen, an denen die Ware hängt. So sieht man den
Gewichtsverlust, ohne den Schrank zu öffnen.

![Zwei Waagen mit Zielgewicht und Vorhersage](../bilder/waagen.webp)

Zu jeder Waage steht das Gewicht, wie viel leichter das Stück geworden ist, der Verlauf und,
wenn ein Zielgewicht eingetragen ist, das voraussichtliche Datum.

## Ein neues Stück aufhängen

1. Waage entlasten, nur der Haken bleibt dran.
2. „Tara“ drücken und bestätigen. Was jetzt an der Waage hängt, zählt ab dann als 0 g.
3. Das Stück aufhängen.
4. „Zielgewicht eingeben“.

Nicht tarieren, solange Ware daran hängt: Dann stimmt der Gewichtsverlust nicht mehr.

## Zielgewicht

<img src="../bilder/zielgewicht.webp" alt="Der Dialog für das Zielgewicht" width="380">

Das Ziel gibt man als Gewicht in Gramm oder als Verlust in Prozent ein, zum Beispiel 30 %. Das
Startgewicht erkennt ReifeOS aus dem Verlauf. Stimmt es nicht, lässt es sich ändern.

Daraus rechnet ReifeOS vor, wann das Ziel erreicht ist. Drei Dinge dazu:

- **In den ersten zwei Tagen gibt es kein Datum.** Am Anfang trocknet vor allem die Oberfläche,
  daraus lässt sich noch nichts ablesen.
- **Das Datum ist eine Schätzung.** „Wahrscheinlich zwischen …“ zeigt die Spanne, in der es in
  etwa vier von fünf Fällen liegt. Je näher das Ziel, desto genauer.
- **Kurz abnehmen stört nicht.** Springt das Gewicht aber plötzlich, hängt für ReifeOS ein
  anderes Stück an der Waage. Dann bittet es um ein neues Zielgewicht.

Ist das Ziel erreicht, kommt auf Wunsch eine Nachricht. Das schaltet ein Admin unter
[Benachrichtigungen](../admin/benachrichtigungen.md) ein.

## Stimmt das Gewicht nicht?

Steht oben rechts „nicht kalibriert“ oder zeigt die Waage bei einem bekannten Gewicht etwas
anderes an, muss ein Admin sie [kalibrieren](../admin/waagen-kalibrieren.md).
