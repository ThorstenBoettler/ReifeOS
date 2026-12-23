# Pi-Agers Firmware für das Nextion-Display

Sechs Dateien aus Pi-Ager, unverändert, nur mit gzip gepackt. ReifeOS bringt sie mit, damit
niemand sie suchen und auswählen muss und ReifeOS nicht von einem anderen Projekt im Netz
abhängt. Auspacken, zum Beispiel für eine microSD-Karte: `gunzip -k NX3224K028.tft.gz`.

- **Quelle:** <https://github.com/Tronje-the-Falconer/Pi-Ager>, Commit
  `9caf2931457e36588232a1ed21092db63a19e759`, dort `var/www/nextion/<Modell>/pi-ager.tft`
- **Copyright:** Pi-Ager-Autoren (siehe [README](../../../../../README.md)), das Programm des
  Displays darin: ITEAD (Nextion)

| Modell | Bytes | SHA-256 der ausgepackten Datei |
| --- | --- | --- |
| NX3224F024 | 1778244 | `e60ef1cb9abb41176c0591025691e97cd7a7497b535a4c8d98cbb6a2a18eb47f` |
| NX3224F028 | 1778244 | `0ce0c952c7377c8ee75c40f29b88c18794fa4111f3a2ee105918efce0b99fc77` |
| NX3224K024 | 4989508 | `de37edb910eca1f370d7db77432d505b7871210dc1d49fea4d3a270c8c255d5f` |
| NX3224K028 | 4989508 | `47fecaf42a96131848914c533e1d1ca6fe1b2364a59153694e92ee85f1d43e74` |
| NX3224T024 | 3540176 | `313f8a18ddc74c5a666ec1fc8cd02209237f4bab046d714abb93b172565b7385` |
| NX3224T028 | 3540176 | `97ddf3dd4cfcb200ccb002bd82b2349d4f2e564b48a451aa42b95a3177537013` |

## Lizenz

Seit 23.12.2026 ist das Repository öffentlich, und ReifeOS gibt es als fertiges Image. Thorsten
hat entschieden, dass diese Dateien wie bei Pi-Ager dabeibleiben (Stand der Prüfung damals):

- Die Seiten, Bilder und Texte stammen von Pi-Ager und stehen wie Pi-Ager unter der GPL v3.
- Jede `.tft` enthält aber auch das Programm, mit dem das Display läuft. Das gehört ITEAD, und
  Nextion ist laut Hersteller nicht Open Source (<https://nextion.tech/faqs/>). Eine Erlaubnis
  oder ein Verbot, fertige `.tft`-Dateien weiterzugeben, war dort nicht zu finden. Pi-Ager
  selbst veröffentlicht sie genauso auf GitHub.
- Die GPL verlangt bei der Weitergabe auch den Quelltext, hier die `.HMI`-Datei des Nextion
  Editors. Sie liegt in Pi-Ager (nur für NX3224K024), unter der Quelle oben:
  `var/www/nextion/`.

Meldet sich ITEAD oder jemand von Pi-Ager dagegen, fliegt der Ordner heraus. Dann nimmt man
wieder eine eigene Datei („Hardware“ > „Display“ > „Eigene Datei aufspielen“) oder lädt sie
von Pi-Ager.
