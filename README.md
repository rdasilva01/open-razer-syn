# Open Razer Syn

A settings app for Razer devices on Linux, in the black-and-green style of Razer's own software.

> **This is not an official Razer app.** It is an independent project, not made, supported or approved by Razer Inc.
>
> It works through [OpenRazer](https://openrazer.github.io/), which you need to install first. OpenRazer is a separate
> project, also not from Razer, and this app is not part of it.
>
> **Use it at your own risk.** The app changes settings on your devices and comes without any warranty.

![The Performance page with a Viper V3 Pro SE](docs/performance.png)

## What it can do

- **Performance**: up to 5 DPI stages, separate X/Y sensitivity, polling rate, scroll wheel options
- **Buttons**: give a mouse button another click, a key or shortcut, a media key, a macro or a DPI stage, or turn it off
- **Macros**: record keys and clicks, change the pauses, and let a mouse button play them
- **Lighting**: effects, colours, brightness and light zones
- **Power**: battery level, sleep timer, low power mode
- **Profiles**: other settings while a certain game is in front, for all devices, and back to normal afterwards
- **Battery icons** in the top bar: seven designs, for each device separately, also after a restart
- **Device**: firmware, driver and USB details
- **Headsets and microphones that OpenRazer doesn't support**: volume, mute and a test, on simple purple pages

Each device only shows what it supports. For example, the Viper V3 Pro SE has no lights, so it has no Lighting tab.

![The Buttons page with three changed buttons](docs/buttons.png)

![The Macros page with the steps of a macro](docs/macros.png)

![The Profiles page with two games](docs/profiles.png)

![The Lighting page with a keyboard and the wave effect](docs/lighting.png)

| Your devices | Battery and power |
| --- | --- |
| ![The dashboard with three devices](docs/dashboard.png) | ![The Power page with the battery level](docs/power.png) |

![The purple page of a headset with volume and tests](docs/headset.png)

The pictures were taken with simulated devices.

## Start it

    git clone https://github.com/rdasilva01/open-razer-syn
    cd open-razer-syn
    ./open-razer-syn

Add it to your app menu, or take it out again:

    ./install.sh
    ./install.sh --remove

The menu entry points to this folder. If you move the folder, run `./install.sh` again.

## What it needs

OpenRazer, GTK 4.10 or newer and Python 3. On Ubuntu 24.04:

    sudo apt install openrazer-meta python3-gi python3-gi-cairo gir1.2-gtk-4.0

## Good to know

- Changes are applied at once, there is no save button.
- The app checks the battery every 5 minutes, the battery icon as often as you choose. The DPI is only followed while the Performance page is in front.
- Settings are kept after a restart. OpenRazer brings back the DPI, polling rate and lighting. DPI stages, the sleep
  timer and low power mode are kept by the device itself.
- By default OpenRazer doesn't bring lighting effects back. The app turns that on (`restore_persistence` in
  `~/.config/openrazer/razer.conf`) when you choose an effect. It then applies to all your Razer devices.
- A wireless mouse doesn't answer while it sleeps. The app says so and continues when you move it.
- Per-key lighting and on-board profiles are not included.

## Mouse buttons

You can change the left, right and side buttons and the wheel click. Scrolling, the DPI button and extra buttons
that some mice have can't be changed. One button always has to stay a left click.

The changes are made on this computer, not in the mouse, so they don't come along to another computer. The app starts
a small helper with your session, but only while a button is changed. Moving, scrolling and unchanged buttons never
pass through it: Linux only wakes it up for the buttons you gave a new job. When it stops, all buttons work as usual.

    systemctl --user status open-razer-syn-buttons    # is it running?

Keys and media keys need access to `/dev/uinput`. Many systems already allow it, for example when Steam is installed.
If the app says that Linux doesn't let it press keys, run this and restart your computer:

    echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/70-open-razer-syn.rules

This lets programs you start press keys for you.

## Macros

Press “New macro”, then “Record”, and press your keys. Mouse clicks count inside the green field. Afterwards you can
change or remove every step, or use the same pause everywhere. Then give the macro to a button on the Buttons page of
your mouse and choose how it plays: once, several times, while you hold the button, or on and off.

- **Some online games don't allow macros and can ban you for them.** Check the rules of your game first.
- Don't record passwords. Macros are saved as readable text in `~/.config/open-razer-syn/macros.json`.
- A macro always lets go of its keys at the end, also when you unplug the mouse. One that repeats stops when the screen
  is locked, if your desktop tells systemd about it (GNOME and KDE do).
- Moving the mouse and scrolling are not recorded.
- On Wayland, GNOME asks once if the app may receive system shortcuts. Without it, keys like Super can't be recorded.

Macros are played by the same small helper as the mouse buttons, and need the same access to `/dev/uinput`.

## Profiles

A profile belongs to one or more games. It has its own DPI stages, polling rate, scroll wheel options, mouse buttons and
lighting for every device. Choose a Steam game or any program that is open, then press “Change these settings”: the
pages of your devices now change the profile until you press “Done”.

The switch takes about a second. When you leave the game, your normal settings come back after two seconds, so a quick
Alt+Tab changes nothing. Changes you make with the DPI button in a game only last until you leave it. The sleep timer
and low power mode are not part of a profile.

A small program does this. It starts with your session, but only while you have a profile, and does nothing until
another window comes to the front:

    systemctl --user status open-razer-syn-profiles    # is it running?

Before it changes anything, it writes your normal settings to `~/.local/state/open-razer-syn/normal.json`. So they also
come back after a crash or a power cut, and when a mouse was asleep at the end of a game.

Games are recognised through X11. In a Wayland session this works for games that run through XWayland, like the Windows
games of Steam, but not for games that use Wayland directly.

## Battery icons

![The seven designs of the battery icon](docs/battery-icons.png)

Switch on “Show it in the top bar” on the Power page of a device. Every device has its own design and its own time
between two checks. The colour is green, yellow below 50%, red below 20% and light blue while charging. Click on the icon
to check at once or to open the app. A wireless mouse that sleeps keeps showing its last level.

A small program shows the icons. It starts with your session, but only while an icon is switched on:

    systemctl --user status open-razer-syn-battery-icons    # is it running?

GNOME only shows such icons with the extension “AppIndicator and KStatusNotifierItem Support”. Ubuntu already has it.
On desktops that don't show text next to an icon, “Symbol and number” has no number.

## Headsets and microphones

Razer headsets, microphones and speakers that OpenRazer doesn't support are shown in purple. The app can't change
their Razer settings, only what Linux can do with every sound device: volume, mute, a test sound and a test recording.
A recording stays in memory and is gone when you close the app. This needs PipeWire with WirePlumber, which most
Linux desktops use today (`pw-dump`, `pw-cat` and `wpctl`).

The battery only works for the Barracuda X (2022) with its wireless receiver (`1532:0550`). Asking this headset too often
has been reported to mute it, so 10 minutes is the shortest time between two checks. The app and the battery icon share
the answer in `$XDG_RUNTIME_DIR/razer-headset-battery.json`, so they don't ask twice. Linux has to allow it once. Run this, then plug the receiver out and in again:

    echo 'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1532", ATTRS{idProduct}=="0550", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-barracuda-battery.rules
    sudo udevadm control --reload

## Files

| File | What it does |
| --- | --- |
| `open_razer_syn/backend.py` | Talks to OpenRazer in the background |
| `open_razer_syn/startup.py` | Saves what OpenRazer should do when it starts |
| `open_razer_syn/sound.py` | Finds headsets and microphones, sets their volume and tests them |
| `open_razer_syn/sound_page.py` | Their purple pages |
| `open_razer_syn/barracuda.py` | Battery of the Barracuda X |
| `open_razer_syn/buttons.py` | What each mouse button does, and the file that keeps it |
| `open_razer_syn/helper.py` | Runs in the background while a mouse button is changed, and plays the macros |
| `open_razer_syn/profiles.py` | What is in a profile, and the files that keep it |
| `open_razer_syn/profiles_page.py` | The Profiles page |
| `open_razer_syn/switcher.py` | Switches the profiles in the background |
| `open_razer_syn/games.py` | Finds Steam games and recognises a program by its window |
| `open_razer_syn/windows.py` | Asks X11 which window is in front |
| `open_razer_syn/macros.py` | What is in a macro, and the file that keeps it |
| `open_razer_syn/macros_page.py` | The Macros page |
| `open_razer_syn/keys.py` | Chooses a key and records a macro |
| `open_razer_syn/battery_icons.py` | The designs of the battery icons, and the file that keeps the settings |
| `open_razer_syn/battery_card.py` | The battery cards on the Power pages |
| `open_razer_syn/tray.py` | Shows the battery icons in the background |
| `open_razer_syn/service.py` | Starts and removes the background programs |
| `open_razer_syn/window.py` | Window, dashboard, settings and messages |
| `open_razer_syn/pages.py` | The pages for one device |
| `open_razer_syn/widgets.py` | Sliders, cards, buttons, battery ring and device pictures |
| `open_razer_syn/style.css` | Colours, fonts and spacing |
| `open_razer_syn/art/` | The finished device pictures |
| `open_razer_syn/icons/` | The app icon in all sizes |
| `docs/` | The pictures on this page |
| `artwork/` | The 3D models, the snake logo (`logo.py`) and the scripts that make the pictures and the icon |

## Device pictures

The pictures are rendered from 3D models written for this app, using published measurements of the real devices.
The light is a separate layer, so it takes on the colours chosen in the app. To change a model and render it again
(needs g++, numpy, scipy and Pillow):

    python3 artwork/make_art.py --draft mouse     # quick look
    python3 artwork/make_art.py                   # everything, a few minutes
    python3 artwork/make_icon.py                  # the app icon

## Tests

The tests click through the app with simulated devices. They need the OpenRazer source code for the simulator:

    export OPENRAZER_SOURCE=~/openrazer
    tests/simulate.sh "razerviperv3prosewireless razerbasiliskv3" python3 tests/test_app.py
    tests/simulate.sh razerviperv3prosewireless python3 tests/test_buttons.py
    tests/simulate.sh razerviperv3prosewireless python3 tests/test_macros.py
    tests/simulate.sh "razerviperv3prosewireless razerbasiliskv3" python3 tests/test_profiles.py
    tests/simulate.sh razerviperv3prosewireless python3 tests/test_sound.py
    tests/simulate.sh razerviperv3prosewireless python3 tests/test_tray.py
    tests/simulate.sh razerviperv3prosewireless python3 tests/test_timing.py
    tests/simulate.sh "razerviperv3prosewireless razerbasiliskv3 razerblackwidowv4" python3 tests/test_restart.py
    tests/simulate.sh "razerviperv3prosewireless razerblackwidowv4" python3 tests/screenshot.py /tmp/pictures

## License

Copyright (C) 2026 rdasilva01

Open Razer Syn is free software: you can use, share and change it under the terms of the GNU General Public License,
version 2 or (at your option) any later version, the same license as OpenRazer. It comes without any warranty.
See [LICENSE](LICENSE) for the full text.

One file, `open_razer_syn/barracuda.py`, is based on
[razer-barracuda-x-linux](https://github.com/AEmirhannn/razer-barracuda-x-linux) and is under version 3 of the license,
see [LICENSE-GPL-3](LICENSE-GPL-3). So the app as a whole can only be shared under version 3.

Razer and the names of its products are trademarks of Razer Inc. and are only used here to say which devices the app
works with. The pictures and the logo are original work, no pictures or logos of Razer are used.
