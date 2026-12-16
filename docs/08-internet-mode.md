# Internet mode (opt-in)

## What it is

By default Glade talks only on the **local network** (RNS `AutoInterface`): two laptops on the same Wi-Fi, no servers. That cannot reach a friend on another network. **Internet mode** adds one extra RNS interface so two Glade instances on different networks can meet through a **shared Reticulum node** (a TCP server both can reach).

It is **off by default**, and it is the only place where Glade uses a server.

## What the node can and cannot see

- **Cannot read messages.** A basket is encrypted to the recipient with a libsodium Box and signed by the sender before it reaches RNS (see [Messages](03-messages.md)). RNS then encrypts the packet again to the destination.
- **Can see metadata:** which destinations talk, when, how often, and the sizes and IP addresses of the connections. Anyone who knows two users' keys can compute their destinations and check whether they talk through the node. If that matters to you, host the node yourself.
- The TUI and the CLI say this where you turn the mode on.

## Settings (all in `settings.json` in the data folder)

| Key | Meaning | Default |
|-----|---------|---------|
| `node` | `host:port` of a shared node to connect to (a `TCPClientInterface`). Empty = none. | `""` |
| `listen` | Host a node on this computer (a `TCPServerInterface` on `0.0.0.0`). | `false` |
| `listen_port` | The TCP port used when hosting. | `4965` |
| `local` | Keep the local-network interface. No screen for this one: it exists for tests and internet-only setups. | `true` |

Set them in the TUI (menu, **5. Network settings**) or the CLI (menu **5**, then 2 or 3). The values are validated (hostname, IPv4 or `[IPv6]`, port 1 to 65535) because they are written into the generated RNS config. **Changes apply the next time you start Glade.** If RNS is off, none of this runs.

## Option A: one of you hosts, the other connects

Needs a machine the other person can reach on a TCP port (see "Reachability" below).

1. **Host** (Alice): Network settings, **Host a node on this computer**, port `4965` (any port will do). Restart Glade. Allow the port in the firewall and forward it on the router if you are behind one (below).
2. **Client** (Bob): Network settings, **node** = `alice-address:4965`, Save. Restart Glade.
3. Swap keys as usual (QR or paste), add each other as contacts, and chat.

Only two people can use this directly. The hosting Glade does **not** forward traffic between two other clients (relaying is M2), so with three or more people use option B.

Hosting opens the TCP port on all of this computer's network addresses, to anyone who can reach it (the app does not warn about that when you switch it on). Anyone who connects sees only encrypted packets, but they can fill the node with traffic. Turn hosting off when you are done.

**Trying it on one computer** (two data folders, two terminals): both Glades also start the local-network interface, and the second one cannot bind its port, so RNS fails to start in it and the TCP interface with it ("RnsTransport could not start"). For this test only, put `"local": false` in `settings.json` of **both** data folders (no screen sets it). On two real machines nothing needs changing.

**There is no "connected" indicator.** Neither screen says whether the node is reachable: they only show what is set. If nothing arrives, read `<data folder>/reticulum/logfile` (see "If it does not connect").

## Option B: a small shared node with `rnsd`

For a spare machine or a VPS that everyone can reach. `rnsd` comes with the `rns` package that Glade already depends on (`.venv/bin/rnsd`), or install it anywhere with `pip install rns`.

1. Create `~/.reticulum/config` on the node machine:

   ```
   [reticulum]
     enable_transport = Yes
     share_instance = No

   [logging]
     loglevel = 4

   [interfaces]
     [[Glade node]]
       type = TCPServerInterface
       enabled = yes
       listen_ip = 0.0.0.0
       listen_port = 4965
   ```

   `enable_transport = Yes` is what lets the node pass packets and announces between the clients. Every interface needs `enabled = yes`, or RNS skips it without saying so.
2. Run it: `rnsd` (or `rnsd --config /path/to/dir`). Keep it running with a process manager of your choice, for example a systemd service. `rnsd` prints nothing to the terminal with this config: it writes `logfile` in its config folder, and with `loglevel = 4` that file only says "Started rnsd". Check that it listens with `ss -ltn | grep 4965` (or from another machine: `nc -vz node-address 4965`).
3. Open the TCP port in the node's firewall (for example `ufw allow 4965/tcp`) and in the cloud provider's security group if there is one.
4. On every Glade instance: Network settings, **node** = `node-address:4965`, Save, restart Glade.
5. Add each other as contacts and chat. The first message may wait a few seconds for the other side's announce to travel through the node; the Forager retries by itself and also as soon as the announce arrives.

## If it does not connect

Glade's own RNS log is `<data folder>/reticulum/logfile` (default data folder: `~/.local/share/glade`). Look at its last lines:

- `Initial connection ... could not be established: [Errno 111] Connection refused`: nothing listens on that host and port (node not running, wrong port, or a firewall that rejects).
- `... [Errno -2] Name or service not known`: the host name does not resolve.
- A firewall that silently drops the packets (not tested here, no such firewall on the QA machine): expect no clear error, only a long wait. Test the port from the other machine with `nc -vz node-address 4965` first.
- `AutoInterface ... No multicast echoes received`: the local-network side cannot find peers. It is unrelated to the internet node and appears on many Wi-Fi networks.

Glade retries the connection by itself every 5 seconds. Messages stay pending until it works.

## Reachability, firewalls and CGNAT

- The side that **listens** must be reachable from the other side's network on that TCP port. A home router needs a **port forward** (TCP, the port above, to the hosting computer's LAN address), and the computer's own firewall must allow it.
- **CGNAT.** Many mobile and some home providers put you behind carrier-grade NAT: your router has no public IPv4 address of its own, so a port forward cannot work. Signs: the router's WAN address is in `100.64.0.0/10` or `10.x`/`192.168.x`, or differs from what a "what is my IP" site shows. If **both** people are behind CGNAT, neither can host: use a node on a VPS (option B), or an IPv6 address if both sides have working IPv6.
- Outbound connections (the client side) normally work from behind NAT with no setup.
- A dynamic home IP changes: use a dynamic DNS name as the `host`.
- A VPN or overlay network (WireGuard, Tailscale and similar) that gives both machines a reachable address would also work with option A, with that address as the host. This has not been tried.

## Public nodes

Glade does not ship or recommend any public node address, and none has been tested. If you use a public Reticulum node run by someone else, they see the metadata above. Prefer your own.

## What was tested

On **one machine only** (`tests/test_rns_live.py`; skip it with `GLADE_SKIP_LIVE=1`). Each Glade node is its own process with its own data folder, started with real RNS:

- one Glade hosting (`TCPServerInterface`) and one connecting (`TCPClientInterface`) over `127.0.0.1`, a message each way;
- both connecting to a separate `rnsd` process (`enable_transport = Yes`), a message each way;
- a message sent while the friend's process was stopped stays pending and arrives when the same user starts again;
- hosting on a port that is already in use: the app reports it and keeps running (RNS alone would have killed it).

All with the local-network interface off, so only the TCP path could carry the messages. Measured delays are in [the plan](06-plan.md). **Nothing here has been tested across two real networks**: NAT, firewalls, CGNAT, real latency and a real VPS are untested and are for you to try.
