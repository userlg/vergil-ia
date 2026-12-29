<div align="center">

<img src="assets/vergil_logo.svg" width="96" alt="Vergil IA logo">

# Vergil IA

**You write a goal. Vergil plans it with Gemini, acts with mouse and keyboard, and checks every step by looking at the screen.**

[Live demo video and architecture](https://userlg.github.io/vergil-ia/)

<img src="docs/img/panel.png" width="340" alt="Vergil control panel after simulating 5 requests">

</div>

> Prototype. The application interface and the demo data are in Spanish.

## The demo

A **fictitious** home renovation request on the left, a form on the right. Vergil reads the request, fills in the seven fields, saves and verifies the result.

<div align="center">
<img src="docs/img/simulacion.png" width="720" alt="Simulation: boxes showing where Vergil would click">
<br><sub>From the terminal, a simulation saves an image showing where it would click. From the panel, it fills in the demo on screen without using your mouse or keyboard (1 to 100 fictitious requests).</sub>
</div>

## How it works

```mermaid
flowchart LR
    A([Goal]) --> B[Plan<br/>what to do]
    B --> L[Locate<br/>where to click]
    L --> C[Run one step]
    C --> D{Does the screenshot<br/>confirm it?}
    D -- no --> B
    D -- yes --> E{Steps left?}
    E -- yes --> C
    E -- no --> G{Goal<br/>reached?}
    G -- no --> B
    G -- yes --> F[Check in code,<br/>no AI]
    F --> M([Save the procedure])
```

## Safety

- **Simulation by default.** Only real mode moves the mouse. A panel simulation writes into the demo through an internal channel, using the coordinates the model returns: the demo itself checks each step, and Gemini plans, locates and verifies only the final result. In real mode, Gemini checks every step with a screenshot.
- **Emergency stop:** `Esc` key, or move the mouse to the top left corner.
- **Its own window only:** the screenshot is requested from the demo window, so it includes nothing above or beside it. A click outside the window, or loss of focus, aborts the run.
- **Model fallback:** one model plans and another verifies; if one fails, the retry goes to the other, respecting the requests-per-minute limit.
- **No server-side storage:** requests are sent with `store=False`.
- **Memory without data:** `memory/procedure.json` stores the order of the controls, not what was typed.

## Installation

You need Windows 10/11, Python 3.13 and a [Gemini API key](https://aistudio.google.com/apikey).

```powershell
git clone https://github.com/userlg/vergil-ia
```

```powershell
cd vergil-ia
```

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
```

```powershell
Copy-Item .env.example .env
```

Open `.env` and set your key.

## Usage

Control panel:

```powershell
.venv\Scripts\python main.py
```

From the terminal, in simulation:

```powershell
.venv\Scripts\python main.py --cli
```

| Option | Effect |
| --- | --- |
| `--real` | Moves the mouse and types |
| `--solicitud 2` | Uses the second fictitious request |
| `--imprevisto` | Opens a popup halfway through to force a replan |

The **Probar conexión** (test connection) button makes a minimal real request. If it fails, the panel disables execution until a test succeeds (or you choose the other engine).

## Choosing and measuring the engine

Gemini (cloud) is the default. Ollama runs the model on your PC, with no key or quota. Select it in the panel, or with `--motor` in the terminal.

Set up Ollama once (several GB to download):

```powershell
winget install --id Ollama.Ollama -e; & "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" pull qwen3-vl:4b
```

Measure aim, verification and timing, without touching mouse or keyboard:

```powershell
.venv\Scripts\python main.py --medir --motor gemini
```

Details are saved to `runs/medicion-<engine>-<date>.json`.

## Tests

```powershell
.venv\Scripts\python -m pytest -q
```

118 tests, with no API key, no network and no mouse movement (their windows open invisibly): agent loop, replanning, stop, window bounds, final check and demo app. A GitHub Actions workflow for Windows is included.

Code coverage was 97 % on 2026-12-29:

```powershell
.venv\Scripts\python -m pytest --cov=src --cov=main --cov-report=term-missing
```

Coverage says which lines run in the tests, not that the mouse and the model work for real.

Each run saves the window screenshots and an `evidencia.json` (steps, verdicts, timings, API calls, final result) in `runs/<date>/`, plus a log with `PENDIENTE`, `ÉXITO`, `ERROR`, `AVISO` and `PARADO` states. The API key is replaced with `***`.

## What has been measured

Measured on 2026-12-27 and 28 on the Gemini free tier, in **rehearsals**: real model and screenshots, with actions applied from inside the app, **without the system mouse or keyboard**.

| | Result |
| --- | --- |
| `--medir` with Gemini (three rounds) | aim 24/24, verification 6/6, 10.9 s average per request including retries |
| Aim (locating separately from planning) | 64 of 64 clicks inside the control, maximum error 4 px |
| Verifier (`gemini-3.1-flash-lite`), including cases it must reject | 7 of 7 |
| Full rehearsals with model fallback | **3 of 6 correct** |
| Duration of one run in those 6 rehearsals | 47 to 110 s |

The three failures: a 503 error (overloaded model), a timeout, and a window that appeared minimized.

Real execution with mouse and keyboard (2026-12-29): the first 2 attempts did not finish (lost focus and a click that did not change field). After the fix: 10 of 10 correct with a fixed plan without AI and 3 of 3 with Gemini, launched from the terminal; 1 correct run from the panel (141 s, one repeated click and 7 retries because the verifier model was overloaded).

Panel simulation: 5 of 5 requests, and 1 of 1 with the popup, one trial each. A batch of 100 has not been tried, and the free tier daily limit can cut it short.

The local engine (`qwen3-vl:latest` on an 8 GB RTX 4060) verified 6 of 6 steps but **failed to plan and locate (0 of 8)**. It is not usable for the demo today.

## Limitations

- Only tested with its own application, small and high contrast. It is not a general-purpose agent.
- Depends on the internet and on API availability. On the free tier (15 requests per minute and model) runs can be slow or fail.
- The model can be wrong. In one rehearsal it declared the goal reached without saving; the check in code caught it, and the goal is now also verified by screenshot.
- The check in code exists only because the demo knows the correct data.
- In real mode the window must be visible and in the foreground.
- Only text is restored to the clipboard.
- The "memory" reuses the order of the controls. It has not been shown to improve anything and is not learning in a general sense.

## Project layout

```text
main.py              Panel or terminal
src/
  agent.py           Plan, act, verify loop
  brain.py           Gemini
  windows.py         Window capture, mouse, keyboard, stop
  runner.py          Wires everything and saves evidence
  panel.py           Control panel
  demo_app.py        Test application
  demo_data.py       Fictitious requests and the check without AI
tests/               Tests with fakes
```

## Credits

Icons from [Heroicons](https://heroicons.com) v2.2.0, MIT license (`assets/icons/LICENSE-heroicons.txt`).

## License

[MIT](LICENSE). Icons keep their own license, noted above.
