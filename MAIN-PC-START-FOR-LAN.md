# Main PC: start the app so the robot computer can reach it

For whoever helps the user from the robot computer: you cannot run any of this; tell the user which window to use. The user's normal routine is in `D:\Payday\app-start-stop.md` (5 Command Prompt windows). The LAN version below changes only the Backend and Frontend windows. The two Celery workers and Celery Beat are unchanged.
Verified on 19 Dec 2026: with these settings the app was opened from another device on the same network.

**Do not use `D:\Payday\start-payday.bat` for this**: it starts everything for `localhost` only. If it was used, close those windows first (Ctrl+C, order in `app-start-stop.md`).

Replace `<IP>` with the main PC's current address (`ipconfig`, the Wi-Fi/Ethernet "IPv4 Address"; it was `10.195.117.34` on 19 Dec; `192.168.137.1` is the Windows hotspot address, only if the robot is connected to the PC's hotspot).

## Once: before starting
```
sc query Memurai
sc query postgresql-x64-17
```
Both must say RUNNING (if not, Administrator Command Prompt: `net start Memurai` / `net start postgresql-x64-17`).
Firewall, once, in an **Administrator** Command Prompt:
```
netsh advfirewall firewall add rule name="Payday dev 8080/8000" dir=in action=allow protocol=TCP localport=8080,8000 profile=private
```
(If Windows calls the network "Public", use `profile=any` or switch the network to Private.)

## Five Command Prompt windows, in this order
**1. Backend** (new: CORS, FRONTEND_URL, `--host 0.0.0.0`)
```
cd /d D:\Payday\PayDay-Backend
set TZ=UTC
set CORS_ORIGINS=http://localhost:8080,http://<IP>:8080
set FRONTEND_URL=http://<IP>:8080
venv\Scripts\uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
**2. PayDay Celery**
```
cd /d D:\Payday\PayDay-Backend
set TZ=UTC
venv\Scripts\celery -A app.worker.celery_app worker --pool=solo -Q payroll,payroll_priority,docs --loglevel=info
```
**3. Reports Worker**
```
cd /d D:\Payday\PayDay-Backend
set TZ=UTC
venv\Scripts\celery -A app.worker.celery_app worker --pool=solo -n reports@%h -Q reports,reports_ledger,maintenance --loglevel=info
```
**4. Celery Beat** (only one, ever)
```
cd /d D:\Payday\PayDay-Backend
set TZ=UTC
venv\Scripts\celery -A app.worker.celery_app beat --loglevel=info
```
**5. Frontend** (new: API address, `--host`)
```
cd /d D:\Payday\PayDay-Frontend
set VITE_API_BASE_URL=http://<IP>:8000
npm run dev -- --host
```
Wait about 15 seconds. The app is then at `http://<IP>:8080` (API docs at `http://<IP>:8000/docs`).
Nothing in any file was changed: the settings last only while each window is open. Stop with Ctrl+C in each window as in `app-start-stop.md`.

## Problems
- Robot cannot connect at all: robot not on the same network (guest Wi-Fi / client isolation), firewall rule missing, or wrong IP (it changes after reconnecting: re-run `ipconfig`, then restart windows 1 and 5 with the new IP).
- Page loads but sign-in or data fails: open the browser console. A CORS error means the Backend window was started without the `CORS_ORIGINS` line or with a different IP than the one in the browser address bar. The origin must match exactly what is typed in the browser (`http://<IP>:8080`).
- Reports stay Queued: the Reports Worker window is not running. Payroll calculation stays Queued: the PayDay Celery window is not running.
- `--reload` restarts the API when a code file in `PayDay-Backend` changes and costs CPU; for a long soak ask the user whether to drop it (that is their decision).
- Keep the main PC awake and plugged in for the whole run (sleep off), and close heavy apps on it: it is the server being measured.
