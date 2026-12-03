# Garmin San Silvestre uploader

Converts `data/sesiones_san_silvestre.json` into structured Garmin Connect running workouts using `garminconnect` 0.3.21. Python 3.10+ is recommended.

```powershell
python -m pip install -r requirements.txt
python garmin_upload.py
python garmin_upload.py --id sso-2026-12-09
```

The default is dry run. Review the readable summary and serialized payload. `--upload` is required to contact Garmin Connect and create/schedule workouts. For the staged process, first use `--id sso-2026-12-09 --upload`, then confirm it appears correctly on the Forerunner 255 before uploading the rest.

On upload, the script prompts for email and password using terminal input/getpass; it never stores them. Tokens go under `%LOCALAPPDATA%\garmin-connect-tokens` (or `~/garmin-connect-tokens` outside Windows), not in the project. MFA interaction is handled by the package login flow. Authentication and rate-limit failures stop processing without retrying.

Idempotency checks the first 100 owned workouts for a matching name and checks the requested date for any calendar entry. Either match causes a skip. The script does not delete or update workouts. If your library exceeds 100 workouts, raise the `limit` in `garmin_upload.py` before using upload.

Offline tests: `python -m unittest discover -s tests`.
