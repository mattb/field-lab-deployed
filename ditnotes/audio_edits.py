"""Operator sync choices live with the camera's durable inventory record."""
import math
from pathlib import Path

from .audio_timecode import recording_aliases, audio_profile, probe_evidence, set_clock
from .library import _catalog, _lock, _read, _save, _stat
from .project_retry import retry_project


def _record(project, records, asset):
    relative = asset["relative_path"]
    row = records.get(relative)
    if (not row or row["asset_id"] != asset.get("original_asset_id", asset["id"])
            or not (project / relative).resolve().is_relative_to(project.resolve())):
        raise ValueError("The recording changed. Open the take again.")
    return row


def edit_audio(server, values):
    video_id = values["video_id"]
    action = values["action"]
    shoot = getattr(server, "shoot_library", None)
    recheck = getattr(server, "request_audio_recheck", None)
    catalog = shoot.catalog() if shoot else server.catalog.read()
    assets = {a["id"]: a for a in catalog["assets"]}
    aliases = recording_aliases(assets.values())
    video_id = aliases.get(video_id, video_id)
    video = assets[video_id]
    if (video["kind"] != "video" or Path(video["relative_path"]).suffix.lower() not in (".mp4", ".mov")
            or action not in ("link", "unlink", "reset", "rescan")):
        raise ValueError("Choose a camera recording.")
    if shoot:
        from .multivolume import primary_context
        server = primary_context(shoot, video["primary_id"], server)
    notes = server.project / "_DIT_NOTES"
    key = None
    offset = values.get("offset_seconds") if action == "link" else None
    if action == "rescan":
        path = server.project / video["relative_path"]
        record = _record(server.project, _read(notes/"state.json", {})["paths"], video)
        before = _stat(path)
        if any(record["stat"].get(k) != v for k, v in before.items() if k != "device"):
            raise ValueError("The recording changed. Open the take again.")
        found = probe_evidence(path, deep=True)
        if found is None:
            raise ValueError("Open the recording and try again.")
    else:
        audio = assets[aliases.get(values["audio_id"], values["audio_id"])]
        if audio["kind"] != "audio" or Path(audio["relative_path"]).suffix.lower() not in (".wav", ".wave"):
            raise ValueError("Choose a WAV recording.")
        across = audio.get("primary_id") != video.get("primary_id")
        key = audio["id"] if across else audio.get("original_asset_id", audio["id"])

    def save():
        if shoot:
            shoot.require_profile(video["primary_id"])
        with _lock(notes):
            state = _read(notes/"state.json", None)
            identity = _read(notes/"project.json", None)
            records = state["paths"]
            rec = _record(server.project, records, video)
            changed = False
            if action == "rescan":
                if before != _stat(path):
                    raise ValueError("The recording changed. Open the take again.")
                old = rec.get("timecode_audio")
                if found or not old:
                    set_clock(rec, found)
                    changed = audio_profile("", old) != audio_profile("", found)
            else:
                other = shoot.require_profile(audio["primary_id"]) if across else server.project
                source = _read(other/"_DIT_NOTES/state.json", {})["paths"] if across else records
                wav = _record(other, source, audio)
                if action == "link" and (type(offset) not in (int,float) or not math.isfinite(offset)
                        or not all(r.get("duration") and math.isfinite(r["duration"]) and r["duration"] > 0
                                   for r in (audio,video)) or not -audio["duration"] < offset < video["duration"]):
                    raise ValueError("Choose an offset where both recordings play.")
                # A reset must clear older exclusions on every physical copy.
                def copies(rows, target):
                    digest = target.get("sha256")
                    return [row for row in rows.values() if row is target or
                            (digest and row.get("sha256") == digest)]
                prefix = audio["primary_id"] + "::" if across else ""
                keys = {prefix + raw for row in copies(source, wav)
                        for raw in (row["asset_id"], *row.get("retired_ids", []))}
                for camera in copies(records, rec):
                    choices = camera.get("audio_overrides", {})
                    for alias in keys.intersection(choices):
                        choices.pop(alias)
                if action != "reset":
                    rec.setdefault("audio_overrides", {})[key] = offset
            _save(notes/"state.json", state)
            if changed and recheck:
                recheck()
            current = _catalog(notes, identity, records, changed={video["relative_path"]})
            with server.metadata.store(current) as store, store._transaction():
                store._audit("audio_sync", dict(video_id=rec["asset_id"], audio_id=key, action=action, offset=offset))
            return current

    updated = retry_project(save, timeout=10)
    server.metadata.changed.set()
    if shoot:
        shoot.refresh(video["primary_id"])
        updated = shoot.catalog()
    camera = next(a for a in updated["assets"] if a["id"] == video_id)
    return {name: camera.get(name, []) for name in ("synced_audio", "audio_candidates", "combined_transcript", "synced_transcript")} | {"audio_match_reason": camera.get("audio_match_reason")}
