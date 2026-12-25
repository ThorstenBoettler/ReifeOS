# Zugriff von unterwegs

Im Heimnetz ist ReifeOS unter `http://…:8080` erreichbar. Eine **https-Adresse** brauchst du,
wenn du

- von unterwegs in den Schrank schauen willst,
- [Browser-Push](benachrichtigungen.md) nutzen willst,
- ReifeOS als richtige App aufs Handy legen willst.

ReifeOS selbst spricht nur http. Das https übernimmt ein Reverse-Proxy davor, zum Beispiel der
Nginx Proxy Manager auf einem NAS. Bitte **nicht** einfach Port 8080 am Router öffnen: Dann
ginge das Passwort unverschlüsselt durchs Internet.

Wer nur selbst hineinschauen will und keine eigene Domain hat, kommt auch mit einem VPN ins
Heimnetz zum Ziel, etwa dem des Routers. Push und App gehen damit nicht.

## Nginx Proxy Manager

1. Dem Pi im Router eine feste IP-Adresse geben.
2. Unter „Proxy Hosts“ einen neuen anlegen: als „Domain Names“ deine Adresse, „Scheme“ `http`,
   die IP-Adresse des Pi, „Forward Port“ `8080`.
3. **„Websockets Support“ einschalten.** Sonst zeigt die Übersicht nur „Keine Verbindung“.
4. Unter „SSL“ ein Zertifikat anfordern, „Force SSL“ einschalten.
5. Die https-Adresse öffnen und anmelden.

## Dem Proxy trauen

Ohne diesen Schritt geht alles, aber für ReifeOS kommen alle Anfragen vom Proxy: Fünf falsche
Passwörter von irgendwem sperren dann alle, die über ihn kommen. Auf dem Pi in
`/etc/reifeos/reifeos.toml` die Adresse eintragen, von der der Proxy den Pi erreicht:

```toml
[api]
trusted_proxies = ["192.168.1.5"]
```

```sh
sudo systemctl restart reifeos
```

Welche Adresse das ist, zeigt nach einer Anmeldung über den Proxy das
[Protokoll](hilfe.md#das-protokoll) in der Zeile „Anmeldung von …“.

## Große Dateien

Ein Backup als Datei einzuspielen scheitert über den Proxy oft an dessen Grenze für große
Dateien. Entweder dafür direkt die Adresse im Heimnetz nehmen, oder im Proxy unter „Advanced“
den Wert `client_max_body_size` erhöhen.
