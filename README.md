# Open Razer Syn

A settings app for Razer devices on Linux, in the black-and-green style of Razer's own software.
It works through [OpenRazer](https://openrazer.github.io/), like RazerGenie does.

- **Performance**: up to 5 DPI stages, separate X/Y sensitivity, polling rate, scroll wheel options
- **Lighting**: effects, colours, brightness and light zones
- **Power**: battery level, sleep timer, low power mode
- **Device**: firmware, driver and USB details

Each device only shows what it supports. For example, the Viper V3 Pro SE has no lights, so it has no Lighting tab.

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
- The battery is checked every 5 minutes. The DPI is only followed while the Performance page is in front.
- A wireless mouse doesn't answer while it sleeps. The app says so and continues when you move it.
- Button remapping, macros, per-key lighting and on-board profiles are not included.

## Files

| File | What it does |
| --- | --- |
| `open_razer_syn/backend.py` | Talks to OpenRazer in the background |
| `open_razer_syn/window.py` | Window, dashboard, settings and messages |
| `open_razer_syn/pages.py` | The pages for one device |
| `open_razer_syn/widgets.py` | Sliders, cards, buttons, battery ring and device pictures |
| `open_razer_syn/style.css` | Colours, fonts and spacing |
| `open_razer_syn/art/` | The finished device pictures |
| `open_razer_syn/icons/` | The app icon in all sizes |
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
    tests/simulate.sh razerviperv3prosewireless python3 tests/test_timing.py
    tests/simulate.sh "razerviperv3prosewireless razerblackwidowv4" python3 tests/screenshot.py /tmp/pictures

---

An independent project. Not made, supported or approved by Razer Inc. The pictures and the logo are original work, no pictures or logos of Razer are used.
