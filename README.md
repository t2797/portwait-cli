# portwait-cli

`portwait-cli` waits for a TCP port to accept connections before a script
continues. It was written for the awkward gap between starting a database and
running migrations: the container is up, the port is not listening yet, and a
fixed `sleep 10` is either too short or simply wasteful.

## Behaviour

- Target syntax is `host:port`; the port must fall in 1..65535.
- Probes are sequential connects with a per-probe socket timeout.
- The sleep between probes starts at `--interval` and grows by 1.5x until `--cap`.
- The whole run is bounded by `--timeout`; the last sleep is clipped to the deadline.
- Exit code 0 means the port opened, 1 means timeout, 2 means bad arguments.
- `--db` records every attempt in sqlite, so repeated runs leave a trail.
- `--json` prints a single object; `--quiet` drops the human readable line.

## Usage

```
$ portwait 127.0.0.1:5432 --timeout 30 --interval 0.5
127.0.0.1:5432 open after 4 probe(s) in 2.31s
$ portwait db.internal:5432 --timeout 5 --json --db history.sqlite3
{"attempts": 9, "elapsed": 5.0, "last_error": "Connection refused", "open": false, "target": "db.internal:5432"}
```

## History schema

Each row in `attempts` stores the target, start and finish timestamps, the
probe count, an outcome (`open`, `timeout`, `error`), and the last socket error.
`History.summary()` groups by outcome for quick dashboards or CSV exports.

## Caveats

- IPv4 only; hostnames are resolved by the platform resolver.
- A successful connect says nothing about application readiness.
- The sqlite file is written synchronously, one row per run.

## Tests

```
python -m unittest discover -s tests -v
```
