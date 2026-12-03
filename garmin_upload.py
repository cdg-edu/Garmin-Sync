#!/usr/bin/env python3
"""Convert the custom training plan and optionally upload it."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

TYPE = {
    "calentamiento": (1, "warmup"), "carrera": (8, "interval"),
    "intervalo": (3, "interval"), "recuperacion": (4, "recovery"),
    "vuelta_calma": (2, "cooldown"),
}
TIME = {"conditionTypeId": 2, "conditionTypeKey": "time", "displayOrder": 2, "displayable": True}
DIST = {"conditionTypeId": 3, "conditionTypeKey": "distance", "displayOrder": 3, "displayable": True}
NO_TARGET = {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target", "displayOrder": 1}
PACE_TARGET = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone", "displayOrder": 6}


def pace_to_mps(seconds_per_km: int | float) -> float:
    if seconds_per_km <= 0:
        raise ValueError("pace must be positive")
    return 1000 / seconds_per_km


def pace_label(seconds: int | float) -> str:
    return f"{int(seconds)//60}:{int(seconds)%60:02d}/km"


def map_step(step: dict[str, Any], order: int) -> dict[str, Any]:
    if step["tipo"] == "repetir":
        children = [map_step(child, i) for i, child in enumerate(step["pasos"], 1)]
        return {"type": "RepeatGroupDTO", "stepOrder": order,
                "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat", "displayOrder": 6},
                "numberOfIterations": step["veces"], "workoutSteps": children,
                "endCondition": {"conditionTypeId": 7, "conditionTypeKey": "iterations", "displayOrder": 7, "displayable": False},
                "endConditionValue": float(step["veces"]), "smartRepeat": False}
    sid, skey = TYPE[step["tipo"]]
    is_distance = "distancia_m" in step
    result: dict[str, Any] = {
        "type": "ExecutableStepDTO", "stepOrder": order,
        "stepType": {"stepTypeId": sid, "stepTypeKey": skey, "displayOrder": sid},
        "endCondition": DIST if is_distance else TIME,
        "endConditionValue": step["distancia_m"] if is_distance else step["duracion_s"],
        "targetType": NO_TARGET,
    }
    if "ritmo_s_km" in step:
        pace = step["ritmo_s_km"]
        # Garmin target values are m/s, ordered low to high (slow to fast).
        result.update(targetType=PACE_TARGET,
                      targetValueOne=pace_to_mps(pace["max"]),
                      targetValueTwo=pace_to_mps(pace["min"]))
    if step.get("nota"):
        result["description"] = step["nota"]
    return result


def build_payload(session: dict[str, Any]) -> dict[str, Any]:
    from garminconnect.workout import RunningWorkout, WorkoutSegment
    raw_steps = [map_step(s, i) for i, s in enumerate(session["pasos"], 1)]
    # Construct typed models so serialization follows garminconnect's DTO schema.
    from garminconnect.workout import ExecutableStep, RepeatGroup
    def typed(d):
        if d["type"] == "RepeatGroupDTO":
            d = dict(d, workoutSteps=[typed(x) for x in d["workoutSteps"]])
            return RepeatGroup.model_validate(d)
        return ExecutableStep.model_validate(d)
    duration = total_seconds(session["pasos"])
    workout = RunningWorkout(workoutName=session["nombre"], estimatedDurationInSecs=duration,
        workoutSegments=[WorkoutSegment(segmentOrder=1,
            sportType={"sportTypeId": 1, "sportTypeKey": "running"},
            workoutSteps=[typed(x) for x in raw_steps])])
    return workout.to_dict()


def total_seconds(steps):
    total = 0
    for s in steps:
        if s["tipo"] == "repetir":
            total += s["veces"] * total_seconds(s["pasos"])
        else:
            total += s.get("duracion_s", 0)
    return total


def show_session(s):
    def show(items, indent=""):
        for st in items:
            if st["tipo"] == "repetir":
                print(f"{indent}Repeat {st['veces']} times:")
                show(st["pasos"], indent + "  ")
                continue
            duration = f"{st['duracion_s']}s" if "duracion_s" in st else f"{st['distancia_m']}m"
            p = st.get("ritmo_s_km")
            pace = f", pace {pace_label(p['min'])}–{pace_label(p['max'])}" if p else ""
            note = f", {st['nota']}" if st.get("nota") else ""
            print(f"{indent}{st['tipo']}: {duration}{pace}{note}")
    print(f"\n{s['id']} | {s['fecha']} | {s['nombre']}")
    show(s["pasos"])
    print(f"Total timed duration: {total_seconds(s['pasos'])//60} min (distance steps excluded)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, default=Path("data/training-plan.json"))
    ap.add_argument("--id", dest="session_id")
    ap.add_argument("--upload", action="store_true", help="create and schedule on Garmin Connect")
    args = ap.parse_args()
    data = json.loads(args.file.read_text(encoding="utf-8"))
    sessions = data["sesiones"]
    if args.session_id:
        sessions = [s for s in sessions if s["id"] == args.session_id]
        if not sessions:
            ap.error(f"unknown session id {args.session_id}")
    for s in sessions:
        show_session(s)
        print("Garmin workout payload:")
        print(json.dumps(build_payload(s), ensure_ascii=False, indent=2))
    if not args.upload:
        print("\nDry run: nothing uploaded.")
        return
    from garminconnect import Garmin
    from garminconnect.exceptions import (GarminConnectAuthenticationError,
        GarminConnectConnectionError, GarminConnectTooManyRequestsError)
    email = input("Garmin email: ")
    password = getpass.getpass("Garmin password: ")
    token_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "garmin-connect-tokens"
    api = Garmin(email, password)
    try:
        api.login(tokenstore=str(token_dir))
    except GarminConnectAuthenticationError as e:
        print(f"Authentication failed: {e}", file=sys.stderr); return 2
    except GarminConnectTooManyRequestsError as e:
        print(f"Rate limit reached: {e}", file=sys.stderr); return 2
    except GarminConnectConnectionError as e:
        print(f"Garmin connection/login failed: {e}", file=sys.stderr)
        print("Check your network's trusted CA certificates. If HTTPS inspection is used, set SSL_CERT_FILE to its trusted CA PEM bundle; never disable TLS verification.", file=sys.stderr)
        return 2
    for s in sessions:
        try:
            workouts = api.get_workouts(start=0, limit=100, my_workouts_only=True)
            scheduled = api.get_scheduled_workouts_by_period(s["fecha"], s["fecha"])
            if any(w.get("workoutName") == s["nombre"] for w in workouts):
                print(f"Skip {s['id']}: workout name already exists."); continue
            if scheduled:
                print(f"Skip {s['id']}: calendar already has an entry on {s['fecha']}."); continue
            created = api.upload_running_workout(build_payload_model(s))
            api.schedule_workout(created["workoutId"], s["fecha"])
        except (GarminConnectAuthenticationError, GarminConnectTooManyRequestsError,
                GarminConnectConnectionError) as e:
            print(f"Stopped: {e}", file=sys.stderr); return 2
    return 0


def build_payload_model(s):
    from garminconnect.workout import RunningWorkout
    return RunningWorkout.model_validate(build_payload(s))


if __name__ == "__main__":
    raise SystemExit(main() or 0)
