<h1 align="center">
  <img src="docs/banner.png" alt="Automated Attendance System: the door recognises people and marks the register for you" width="100%">
</h1>

<p align="center">
  <a href="https://github.com/ANKARAHAMSA/Automated-Attendance-System/releases/latest"><img src="https://img.shields.io/github/v/release/ANKARAHAMSA/Automated-Attendance-System?label=latest&color=1e7f5c&labelColor=17352d" alt="Latest version"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-1e7f5c?labelColor=17352d" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/data-stays%20on%20your%20computer-1e7f5c?labelColor=17352d" alt="Data stays on your computer">
</p>

<p align="center">
  Face-recognition attendance for schools, offices and workshops.<br>
  Put a screen at the door. People look at it and walk in. The register fills itself.
</p>

<p align="center">
  <a href="#get-started">Get started</a> &nbsp;&nbsp;
  <a href="#whats-inside">What's inside</a> &nbsp;&nbsp;
  <a href="#how-well-it-works">How well it works</a> &nbsp;&nbsp;
  <a href="#set-it-up-your-way">Set it up</a> &nbsp;&nbsp;
  <a href="#privacy-and-limits">Privacy</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/today-dark.png">
  <img src="docs/today-light.png" alt="The Today page: 17 of 19 people are in, listed by department with arrival times">
</picture>

## At the door

![Three door screens: look at the camera, turn your head to your left, then welcome with the arrival time](docs/door.png)

The head turn is there so nobody can check in with a printed photo. The first time someone is seen is their
arrival, and the last time is their departure. Strangers are refused, and the office gets an alert with a
picture.

Want a second check? Ask for a **printed QR badge** that must belong to the same face, or an **ID card**
found by your own YOLO model.

## Get started

You need a webcam and [uv](https://docs.astral.sh/uv/), which installs Python and everything else for you.

**1. Install uv** on macOS or Linux, then open a new terminal window:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

<details>
<summary>On Windows</summary>

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

</details>

**2. Download the project:**

```bash
git clone https://github.com/ANKARAHAMSA/Automated-Attendance-System.git
```

```bash
cd Automated-Attendance-System
```

**3. Start it:**

```bash
uv run attendance
```

Your browser opens at http://localhost:8000. Create the administrator account, add people and enrol each
face, which takes about ten seconds. Then choose **Open door screen**.

The first enrolment downloads two face models (39 MB) and checks them against their published hashes. After
that it works offline.

> [!TIP]
> Just looking? `uv run attendance demo` opens it with made-up people and three months of attendance. Sign
> in as `demo` with the password `demo-pass`.

## What's inside

### The month at a glance

Each square is one person's day. Half filled means they have arrived, full means the day is complete. Click
any day to correct it or add leave.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/register-dark.png">
  <img src="docs/register-light.png" alt="The Register page: a month of attendance marks for every person">
</picture>

### Reports you can hand over

Daily totals, arrival times and attendance rates, by date and department. Export to Excel or CSV.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/reports-dark.png">
  <img src="docs/reports-light.png" alt="The Reports page: daily attendance, arrival times and a table of rates">
</picture>

### It fits a phone

![Today, the register and a person's page on a phone](docs/phones.png)

### And the rest

| | |
| --- | --- |
| **People** | Guided face enrolment, CSV import, printable badges, a warning if a face is already enrolled |
| **Alerts** | Strangers, failed head turns, missing IDs and borrowed badges, each with a picture |
| **Telegram** | Instant alerts and a daily summary, if you connect a bot |
| **Calendar** | Working hours, working days, a grace period for lateness and closed days |
| **Door screen** | Spoken instructions, locked by your password so nobody can wander into the office pages |
| **Looks** | Light and dark themes |

## How well it works

Version 2 replaced the recogniser. Both were tested on recordings of real people from a public research
dataset:

| Test | Result |
| --- | --- |
| Version 1: photos of strangers accepted as someone enrolled | 303 of 303 |
| Version 2: strangers let in at the door | **0 of 6** |
| Version 2: printed photos let in at the door | **0 of 14** |
| Version 2: enrolled people let in at the door | **12 of 14** |

The other two enrolled people got no result, so they would have to try again. This is a small test, so try
it with your own people and camera before you rely on it.

## Set it up your way

<details>
<summary><b>Telegram alerts</b></summary>

<br>

Copy `.env.example` to `.env`, add your bot token and chat ID, and restart. Choose which messages to send in
Settings. Keep `.env` private; git ignores it.

</details>

<details>
<summary><b>ID cards with your own YOLO model</b></summary>

<br>

Put your trained model at `best.pt`, or set `ATTENDANCE_ID_MODEL` in `.env`. Then install the extra, a large
download because it includes PyTorch:

```bash
uv sync --extra idcard
```

Turn on **Face and ID card** in Settings. Any object your model detects counts as an ID. It does not check
whose ID it is; printed badges do.

</details>

<details>
<summary><b>A tablet or another computer at the door</b></summary>

<br>

Browsers only allow a camera on `localhost` or over HTTPS, so another device needs a certificate:

```bash
uv run attendance --host 0.0.0.0 --ssl-certfile cert.pem --ssl-keyfile key.pem
```

[mkcert](https://github.com/FiloSottile/mkcert) makes certificates for a local network.

</details>

<details>
<summary><b>Moving from version 1</b></summary>

<br>

This brings over the people and dates in `face-reco.db`. The old file is only read, never changed.

```bash
uv run attendance import-legacy face-reco.db
```

Version 1 saved faces as small grey crops that the new models can't use, so enrol each person again.

</details>

<details>
<summary><b>Forgotten password</b></summary>

<br>

```bash
uv run attendance reset-password
```

</details>

## Privacy and limits

- Face pictures and attendance stay in the `data` folder on your computer. Back it up and protect it: it
  holds biometric data, and many countries require people's consent to collect it.
- If you connect Telegram, the alerts you choose are sent through Telegram, with pictures only if you turn those on.
- Deleting a person erases their history and face pictures. Door pictures are deleted after 30 days unless
  you change that.
- The head turn does not stop a video played on a screen, or several photos swapped quickly. Turn on badges
  where that matters.
- Good light on faces matters more than a good camera.

## For developers

| Part | Built with |
| --- | --- |
| Server | Python, FastAPI, SQLAlchemy, SQLite |
| Vision | OpenCV YuNet and SFace, optional Ultralytics YOLO |
| Web app | React 19, TypeScript, Vite |

Run the tests and the linter:

```bash
uv run pytest
```

```bash
uv run ruff check
```

The web app is in `frontend`. Its build is committed to `src/attendance/static`, so nobody needs Node.js to
run it. Rebuild it after a change:

```bash
cd frontend && npm install && npm run build
```

For live reloading, run `uv run attendance --no-browser` and `npm run dev` side by side.
