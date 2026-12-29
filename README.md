# Automated Attendance System

Attendance by face, for schools, offices and workshops. A screen at the door recognises people, checks
that a real person is standing there, checks their ID if you want it to, and marks the register.
Everything runs on your own computer, in the browser.

![Today's roll](docs/today.png)

## Start

You need [uv](https://docs.astral.sh/uv/) and a webcam. Node.js is not needed.

```bash
uv run attendance
```

Your browser opens at http://localhost:8000. Create the administrator account, add people, and enrol
each face, which takes about ten seconds. Then choose **Open door screen**. The first enrolment downloads
two face models (39 MB) and checks them against their published hashes. After that it works offline.

To look around first with made-up people and three months of attendance:

```bash
uv run attendance demo
```

## What it does

**At the door**

- Recognises enrolled people with OpenCV's YuNet and SFace neural networks.
- Asks each person to turn their head left or right, chosen at random, so a printed photo fails.
- Optionally checks an ID: a printed QR badge that must belong to the same face, or an ID card or lanyard
  found by your own YOLO model.
- First time seen is arrival, last time seen is departure. Late arrivals are marked after a grace period.
- Speaks its instructions, and locks the browser so nobody can wander into the office pages.

**In the office**

- **Today**: who is in, late, missing or excused, updated live.
- **Register**: the whole month at a glance. Click any day to correct it or add excused leave.
- **People**: guided enrolment, CSV import, printable badges, and each person's last 12 weeks.
- **Reports**: daily totals, arrival times and attendance rates by date and department, exported to Excel
  or CSV.
- **Alerts**: strangers, failed live checks, missing ID and borrowed badges, with a picture.
- **Settings**: working hours, working days, closed days, strictness and how long to keep door pictures.
- Light and dark themes, and it works on phones.

![The month register](docs/register.png)

![Reports in the dark theme](docs/reports.png)

## Telegram alerts

Copy `.env.example` to `.env`, add your bot token and chat ID, and restart. Choose which messages to send
in Settings. Keep `.env` private; git ignores it.

## Checking ID cards with YOLO

Put your trained model at `best.pt`, or set `ATTENDANCE_ID_MODEL` in `.env`, then install the extra (a
large download, because it includes PyTorch):

```bash
uv sync --extra idcard
```

Turn on **Face and ID card** in Settings. Any object your model detects counts as an ID. It does not check
whose ID it is. Printed badges do.

## Coming from version 1

This brings over the people and dates in `face-reco.db`. The old file is only read, never changed.

```bash
uv run attendance import-legacy face-reco.db
```

Version 1 saved faces as small grey crops that the new models can't use, so enrol each person again.

## Using it from other devices

Browsers only allow a camera on `localhost` or over HTTPS, so a door tablet needs a certificate:

```bash
uv run attendance --host 0.0.0.0 --ssl-certfile cert.pem --ssl-keyfile key.pem
```

[mkcert](https://github.com/FiloSottile/mkcert) makes certificates for a local network.

If you forget the password:

```bash
uv run attendance reset-password
```

## Privacy and limits

- Face pictures and attendance stay in the `data` folder. Back it up, and protect it: it holds biometric
  data, and many countries require people's consent to collect it.
- Deleting a person erases their history and face pictures. Door pictures are deleted after 30 days
  unless you change that.
- The head turn stops printed photos. It does not stop a video played on a screen, or several photos
  swapped quickly. Turn on badges where that matters.
- Good light on faces matters more than a good camera.

## Development

| Part | Built with |
| --- | --- |
| Server | Python 3.11+, FastAPI, SQLAlchemy, SQLite |
| Vision | OpenCV YuNet and SFace, optional Ultralytics YOLO |
| Web app | React 19, TypeScript, Vite |

```bash
uv run pytest
```

```bash
uv run ruff check
```

The web app is in `frontend`. Its build is committed to `src/attendance/static`, so rebuild it after a
change:

```bash
cd frontend && npm install && npm run build
```

For live reloading, run `uv run attendance --no-browser` and `npm run dev` side by side.
