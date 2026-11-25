# Desktop freeze recorder

The user service `freeze-watch.service` records evidence continuously while
the user manager is running. It starts automatically on login and needs no
sudo, browser, additional package, or agent session.

After a screen freeze recovers, run:

```sh
freeze-watch mark
freeze-watch status
```

Install the launcher and the user service once after stowing:

```sh
mkdir -p ~/.local/bin
ln -s ~/.config/freeze-watch/freeze-watch ~/.local/bin/freeze-watch
systemctl --user link ~/.config/freeze-watch/freeze-watch.service
systemctl --user daemon-reload
systemctl --user enable --now freeze-watch.service
```

A manual marker saves roughly two minutes before the marker and twenty seconds
after it. Automatic captures use the same window for a Hyprland IPC timeout,
a stuck GPU/probe reader, new cgroup OOM kills, substantial I/O/memory stalls,
available RAM below 4 GiB, or a recorder sampling gap. Pressure must persist
for three samples. Automatic captures have a five-minute cooldown. A manual
marker during an active capture is included in that capture.

Samples are recorded once per second. Process attribution and the bounded
Hyprland/GPU probes run every five seconds. Process rows contain executable
names, PID/start time, CPU, RSS, major faults, physical read/write counters,
wait channels and cgroup ownership. They do not include command lines,
environment variables, window titles, screenshots or application contents.
Snapshots also collect Hyprland thread states and recent kernel/selected
desktop journal messages. Diagnostic logs stay local and may still contain
machine identifiers or application names. Files and directories are private.

Data is under `~/.local/state/freeze-watch/`:

- `samples.jsonl` and five rotated backups retain a bounded rolling timeline.
- `incident-*.json.gz` contains the timeline, trigger reasons and context.
- `status.json` reports the latest sample, active capture and last saved path.

Rolling logs use 4 MiB per file, at most 24 MiB together. The recorder retains
at most ten incident captures and prunes its captures to keep retained data
within 64 MiB total. Only its own incident files are pruned. The service has
a 128 MiB memory limit and a CPU ceiling of 20% of one core; these are limits,
not expected consumption. It never cleans other files or kills workloads.

To inspect an incident:

```sh
gzip -dc ~/.local/state/freeze-watch/incident-EXAMPLE.json.gz | python3 -m json.tool
systemctl --user status freeze-watch.service
```

Correlate the timestamp with what stopped moving. Rising direct-reclaim,
allocation-stall and memory PSI counters suggest memory pressure. Disk service
time, pending I/O, blocked tasks and wait channels help separate storage waits
from ordinary throughput. Hyprland IPC timeouts with low resource pressure
point toward the compositor/display path; GPU usage alone does not prove a
driver fault. A successful IPC probe does not prove frames were presented.
Triggers are incident candidates, not root-cause verdicts.

One worker handles probes, so an uninterruptible GPU read cannot block the
main recorder or cause replacement probes to accumulate. One context worker
collects journal messages with output/deadline limits. Kernel waits may outlast
SIGKILL, in which case the worker stays occupied and no replacement is started.
This recorder cannot capture exact kernel/GPU call stacks or guarantee evidence
during a hard lockup or power loss. A second, targeted tracing pass may be needed
once the incident identifies a likely subsystem. Suspend/resume, CPU throttling,
or the recorder's own I/O can affect timing; inspect its cgroup counters too.

Stop with `systemctl --user disable --now freeze-watch.service`. Existing
diagnostics remain. Restart with `systemctl --user enable --now freeze-watch.service`.
To remove the setup, stop it first and remove only the installed service and
launcher links, then reload the user manager. No kernel settings were changed.
