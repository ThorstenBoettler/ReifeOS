# Access from outside

In your home network ReifeOS is at `http://…:8080`. You need an **https address** if you want to

- look into the cabinet when you are away,
- use [browser push](benachrichtigungen.md),
- put ReifeOS on your phone as a real app.

ReifeOS itself only speaks http. A reverse proxy in front of it takes care of https, for example
the Nginx Proxy Manager on a NAS. Please do **not** simply open port 8080 on the router: the
password would then go through the internet unencrypted.

If only you want to look in and you have no domain of your own, a VPN into your home network
will do as well, for example the one of your router. Push and app do not work that way.

## Nginx Proxy Manager

1. Give the Pi a fixed IP address in the router.
2. Under “Proxy Hosts” add a new one: your address as “Domain Names”, “Scheme” `http`, the IP
   address of the Pi, “Forward Port” `8080`.
3. **Switch on “Websockets Support”.** Otherwise the overview only shows “No connection”.
4. Under “SSL” request a certificate and switch on “Force SSL”.
5. Open the https address and log in.

## Trusting the proxy

Everything works without this step, but to ReifeOS all requests seem to come from the proxy:
five wrong passwords from anybody then lock out everyone who comes through it. On the Pi, enter
the address from which the proxy reaches the Pi in `/etc/reifeos/reifeos.toml`:

```toml
[api]
trusted_proxies = ["192.168.1.5"]
```

```sh
sudo systemctl restart reifeos
```

After a login through the proxy, the [log](hilfe.md#the-log) shows which address this is, in the
line “Login of … from …”.

## Large files

Restoring a backup from a file often fails through the proxy because of its limit for large
files. Either use the address in your home network for this, or raise the value
`client_max_body_size` in the proxy under “Advanced”.
