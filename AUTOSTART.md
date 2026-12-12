# Autostart and control

The 8.8" stats display on this machine is driven by `main.py`, run as the systemd user service
`turing-smart-screen`, so it starts at login and comes back by itself when the display drops off USB.

## Control

```bash
systemctl --user status  turing-smart-screen       # is it running?
systemctl --user restart turing-smart-screen       # after a theme, config or code change
systemctl --user stop    turing-smart-screen       # until the next login
systemctl --user disable --now turing-smart-screen # stop, and don't start at login
systemctl --user enable  --now turing-smart-screen # undo that
journalctl --user -u turing-smart-screen -f        # live log
```

To use `configure.py`, run it from a terminal, choose Save, then restart the service. Its "Save and
run" button starts a second `main.py` that fights the service for the display. The tray icon's Exit
entry stops the monitor cleanly until the next login (because the service uses `Restart=on-failure`).

## Recovery

`main.py` exits with status 1 when the display is absent at startup or lost while running, and systemd
starts it again: after 5 s at first, backing off to 30 s while the display stays away. The journal then
shows `display lost, exiting`, followed by `No Turing USB display found` once per attempt until it is back.

To check it, unplug the display, wait for those lines, and plug it back in. It should be drawing again
within 30 s.

## Changing what it shows

`config.yaml` selects the theme (`MinimalDark88`), brightness and network interfaces. The theme's
`theme.yaml` and `background.png` are generated: edit the constants in
`res/themes/MinimalDark88/_gen_theme.py` and `make_background.py`, run both with `venv/bin/python`,
then restart the service. The accent colours are set in both files.

To see a change before restarting, render it with live readings to a PNG. This leaves the service
and the display alone:

```bash
venv/bin/python tests/turing_usb/fake_display_run.py . run 15 /tmp/preview.png
```

## Outside the repo

The unit file is `turing-smart-screen.service` in this directory, installed as a copy. After editing it:

```bash
cp turing-smart-screen.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user restart turing-smart-screen
```

USB access comes from `/etc/udev/rules.d/99-turing-smart-screen.rules`, which gives the `dialout`
group (which `ben` is in) read/write on the 8.8" display:

```
SUBSYSTEM=="usb", ATTR{idVendor}=="1cbe", ATTR{idProduct}=="0088", MODE="0660", GROUP="dialout"
```

The venv needs one package beyond `requirements.txt`: `nvidia-ml-py`, for the GPU power, stats and
memory readings (they show `N/A` without it). It is pinned to a standalone `uv`-managed Python 3.14
so Fedora system Python upgrades (e.g. 3.15+) don't break it. To rebuild:

```bash
uv venv --python 3.14 --clear venv && uv pip install --python venv/bin/python -r requirements.txt nvidia-ml-py
```
