<img src="ui/icon.svg" width="72" alt="">

# Sable

A home screen for Windows with local AI. Sable takes the place of your desktop: glass widgets for the time, weather, reminders,
timers, notifications, updates, your files and your computer's health, and a line to ask the model that runs on your own machine.
[Hearth](https://github.com/MochiBoy9/hearth), the coding agent for local models, is part of it.

![The home screen, with sample data](docs/home.jpg)

## The one rule

Everything stays on the home screen. Sable sits behind your windows, never on top of one, and is not in the taskbar or Alt+Tab.
Only something urgent may pop up: a timer that is done, a reminder that is due, a battery that is nearly empty, or Hearth waiting
for your answer. Such an alert never takes the keyboard away from what you are typing.

## Widgets

| Widget | What it does |
|---|---|
| Clock | Digits or hands, seconds, a second city |
| Weather | Now, the next hours and days, and when the rain starts or stops |
| Today | Your day in a few plain sentences |
| Reminders | Type "call Sam tomorrow at 9" or "water the plants every Monday" |
| Timers | Several at once. They still ring if Sable was restarted in between |
| Calendar | The month, with your reminders marked |
| Notifications | From Windows, Hearth and Sable, in one quiet list |
| Ask | A question for your local model, or a timer, reminder or note in one line |
| Local AI | What Hearth is working on, which model is loaded, and whether it fits on the graphics card |
| System | Processor, memory, graphics card, storage, battery |
| Updates | What is waiting for Windows, Hearth and Sable |
| Desktop | The files on your desktop and pinned programs |
| Note | A page to write on |

## Make it yours

Open the sidebar with the handle at the edge of the screen, a right-click, or Ctrl+comma.

- **Widgets:** drag to move, pull the corner to resize, or use the arrow keys. Each widget has its own options and its own glass.
- **Look:** your Windows wallpaper, your own picture or one of four drawn scenes. Frost, tint, accent, corners, size. The glass bends
  light at its edges, and turns light or dark to suit what is behind it.
- **Alerts:** what may pop up, and how loud.
- **Health:** checks storage, drive condition, memory, restarts, startup programs, updates and the local AI, and opens the right page of
  Windows when something needs a look.

![Editing a widget in the sidebar](docs/edit.jpg)

## Install

You need Windows 10 or 11. For the Ask and Local AI widgets you also need [Ollama](https://ollama.com/download) or LM Studio.

1. Download `Sable-windows.zip` from the [latest release](https://github.com/MochiBoy9/sable/releases/latest).
2. Right-click it, choose **Extract All**, and open the `Sable` folder.
3. Double-click `install.cmd`. Windows may warn that the publisher is unknown, because Sable is not code-signed.

Sable then starts whenever you sign in. You can switch that off in the sidebar under **General**, and close Sable there to get the
Windows desktop back. Uninstall it from Windows Settings like any other app.

To build it yourself, install [Python](https://www.python.org/downloads/) and run `powershell -ExecutionPolicy Bypass -File build.ps1`.
To run it without building: `pip install -r requirements.txt`, then `python sable.py`.

## Privacy

- Settings, reminders and notes are in the `.sable` folder of your user. Questions go to the model on your computer.
- Weather comes from [Open-Meteo](https://open-meteo.com), which sees the name you search for and then the coordinates of your town.
- The update check asks GitHub for the newest versions of Sable and Hearth.
- Notifications from other programs are read from a database that Windows keeps for you. Sable only reads it, and nothing leaves the
  computer. You can switch this off under **Alerts**.

## Not included yet

- Only the main screen gets a home screen.
- Windows still shows its own notification banners. Turn on Do not disturb to see them only in Sable.
- Microsoft does not document the notification database, so a Windows update could break that list.
- Sable shows when a new version is out, but does not install it by itself as Hearth does.
- Calendars and mail accounts.

## Development

| File | What it does |
|---|---|
| `sable.py` | Start-up, background work and the local server behind the window |
| `desktop.py` | The place on the Windows desktop, urgent alerts, sounds, file icons |
| `store.py` | Settings and the original layout |
| `agenda.py` | Timers, reminders, and understanding them as sentences |
| `system.py` | Live numbers and health checks |
| `ai.py` | Status of Hearth, Ollama and LM Studio, and quick answers |
| `weather.py`, `toasts.py`, `updates.py` | Weather, notifications from Windows, waiting updates |
| `ui/home.js`, `ui/widgets.js`, `ui/panel.js`, `ui/glass.js` | The grid, the widgets, the sidebar, the glass |

`python -m unittest` runs the tests. `python sable.py --no-window` prints an address to open in a browser while working on the
interface. GitHub also installs every change on a real Windows desktop and checks that it stays behind other windows, survives a
restart of Explorer and never steals the keyboard (`.github/desktop_test.py`).

To add a widget, describe it in `ui/widgets.js` and add its name to `TYPES` in `store.py`. Raising `VERSION` in `updates.py` on `main`
publishes a release.

## License

[MIT](LICENSE)
