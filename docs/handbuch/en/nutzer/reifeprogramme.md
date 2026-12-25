# Curing programs and curing reports

A curing program is a sequence of phases, for example fermenting, reddening, curing and drying.
Every phase has a duration, a temperature, a humidity and the times of the fans. ReifeOS changes
the cabinet over by itself at the start of each phase.

![A curing program with five phases](../bilder/programme.webp)

On the left are all programs, on the right the chosen one with its phases. On a phone you first
see the list, and the program after tapping it.

## Creating a program

1. Choose “New program”, enter a name and, if you like, a description, such as calibre and
   starter culture.
2. Create the phases with “Add phase”. A click on a phase opens it.
3. “Save”.

![A phase opened for editing](../bilder/phase.webp)

| Field | Meaning |
| --- | --- |
| Phase | A name that later appears in the overview and in the report |
| Duration | In days or hours |
| Temperature, humidity | The setpoints of this phase |
| Circulation on, circulation pause | How long the circulation fan runs and how long it then pauses |
| Exhaust on, exhaust pause | The same for the exhaust fan |
| Mode | What the cabinet may do: cool, heat, humidify and dehumidify, see [Control](regelung.md#mode-and-setpoints) |

What a phase leaves empty (“as before”) stays as it was set before. The menu with the three dots
moves, duplicates and removes a phase.

To use an existing program as a template, choose “Duplicate” and change the copy.

## Starting

<img src="../bilder/programm-starten.webp" alt="The dialog for starting a program" width="400">

“Start” asks from which phase and which hour to begin. Normally that is phase 1, hour 1. If the
meat has been hanging for a while, start further on.

Only one program runs at a time. If you start a second one, the first one ends. The dialog tells
you before.

## While it is running

- The [overview](uebersicht.md) shows day, phase, next change and the end.
- **You can change it while it runs.** Changes to the running phase take effect right after
  saving, later phases from their start. A shorter duration ends the running phase if it is over
  with that.
- **Restart and power failure:** the program goes on from the same point. Time in which the Pi
  was off does not count.
- **Restart from …** jumps to another phase or hour.
- **End** stops it early. The values set last stay, and the control goes on with them. The same
  happens at the regular end.

## Sharing and taking over

“Export” saves a program as a file:

- **ReifeOS file:** with everything that belongs to it. The right choice for others with
  ReifeOS. The [description of the ReifeOS file](../../../reifeprogramm-datei.md) (in German)
  shows how it is made up.
- **CSV for Pi-Ager:** a program table for Pi-Ager, without the description.

“Import” reads both back in, ReifeOS files as well as program tables from Pi-Ager. If the name
exists already, the new program gets “(imported)” after its name. Have a look at the phases
before you start it: they are someone else's values.

## Curing report

![The list of curing reports](../bilder/reifeprotokolle.webp)

“Curing reports” lists every curing that has run or is running now. “PDF” makes the report for
it:

- start, end and phases with setpoints and measured values,
- charts of temperature, humidity, weight and meat probes,
- measurements and switchings per day, weight loss and events.

![Two pages of a curing report](../bilder/reifeprotokoll.webp)

If the program is still running, the report shows the state so far. “Append every single
switching” adds every switching on and off with its time. This can be many pages.

The PDF comes in the language the interface is in.
