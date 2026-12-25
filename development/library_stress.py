"""Disposable playback, note recovery, and cleanup test. Run from repo root.

Build viewer/dist, install Playwright for Node and Chrome, and make ffmpeg
available. Only generated media is used. Models and automatic search publication
are deliberately disabled. No active laptop configuration is loaded.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ditnotes import library as lib
from ditnotes.server import create_server
from ditnotes.project_store import ProjectStore
from ditnotes.metadata_api import MetadataAPI
from tests.test_metadata_api import Backend
from unittest.mock import patch
import tempfile, subprocess, threading, time, json


def main():
    if not (ROOT / "viewer/dist/index.html").exists():
        raise RuntimeError("Build the viewer before this test.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        project = root / "Ingests"
        notes = project / "_DIT_NOTES"
        sources = []
        for i, color in enumerate(
            ["red", "green", "blue", "pink", "yellow", "magenta"]
        ):
            subprocess.run(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=c={color}:s=640x360:r=24:d=8",
                    "-c:v",
                    "libx264",
                    "-movflags",
                    "faststart",
                    str(root / f"{i}.mp4"),
                    "-vframes",
                    "1",
                    str(root / f"{i}.jpg"),
                ],
                check=True,
            )
        for card in range(97):
            folder = project / f"202612{card%14+1:02d}" / f"Card-{card:03d}" / "DCIM"
            folder.mkdir(parents=True)
            sources.append(folder.parent)
            for i in range(20):
                (folder / f"F{card:03d}-{i:03d}.MP4").write_bytes(
                    (root / f"{i%6}.mp4").read_bytes()
                )
        now = time.monotonic()
        lib.reconcile(project, input_paths=sources)
        print("Inventory time", time.monotonic() - now)
        for i in range(6):
            (notes / f"{i}.jpg").write_bytes((root / f"{i}.jpg").read_bytes())
        state = json.loads((notes / "state.json").read_text())
        identity = json.loads((notes / "project.json").read_text())
        with ProjectStore(notes / "project.sqlite3", identity["id"]) as store:
            for path, record in state["paths"].items():
                record.update(duration=8)
                if path.endswith(("F096-019.MP4", "F095-019.MP4")):
                    record["sha256"] = lib._sha(project / path)
                    store.bind_content(record["asset_id"], record["sha256"])
        (notes / "state.json").write_text(json.dumps(state))
        cat = lib._catalog(notes, identity, state["paths"])
        for i, a in enumerate(cat["assets"]):
            a["poster_url"] = f"/notes/{i%6}.jpg"
            a["transcript"] = [
                dict(start=j, end=j + 1, text=f"Fish test caption {j}")
                for j in range(8)
            ]
            a["highlights"] = [
                dict(seconds=j, image_url=f"/notes/{j}.jpg", note="Sample")
                for j in range(6)
            ]
        (notes / "catalog.json").write_text(json.dumps(cat))
        test_tool = root / "tool"
        test_tool.mkdir()
        import shutil

        shutil.copytree(ROOT / "viewer/dist", test_tool / "viewer/dist")
        mutate = MetadataAPI.mutate

        def verify_while_tagging(api, path, payload):
            result = mutate(api, path, payload)
            if path == "/api/asset-tags" and payload.get("tags") == ["Mistake"]:
                # While the acknowledgement is in flight, verification finds
                # an earlier copy with tags of its own.
                with api.store() as store:
                    store.set_asset_tags("verified-take", ["Other ingest"], 0)
                    store.bind_content(payload["content_id"], "verified-take")
            return result

        with patch.object(MetadataAPI, "mutate", verify_while_tagging), patch("ditnotes.server.SearchBackend", Backend), patch(
            "ditnotes.metadata_api.MetadataAPI._loop", return_value=None
        ):
            server = create_server(project, 0, test_tool)
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                subprocess.run(
                    [
                        "node",
                        ROOT / "development/library_stress.cjs",
                        f"http://127.0.0.1:{server.server_port}",
                        identity["id"],
                        next(a["id"] for a in cat["assets"] if a["name"]=="F096-019.MP4"),
                    ],
                    check=True,
                    timeout=90,
                )
                with ProjectStore(notes / "project.sqlite3", identity["id"]) as store:
                    assert (
                        store.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    )
                    assert (
                        store.db.execute("select count(*) from annotations").fetchone()[
                            0
                        ]
                        == 1
                    )
                    assert [t["name"] for t in store.asset_tags("verified-take")["tags"]] == ["Other ingest"]
                    assert len(list(project.rglob("*.MP4"))) == 1939
                    assert list(project.rglob("F095-019.MP4"))
                    assert not list(project.rglob("F096-019.MP4"))
                    assert not list((notes / ".quarantine").glob("*.bin"))
            finally:
                server.shutdown()
                server.server_close()
                t.join()
                subprocess.run(["du", "-sh", tmp])


if __name__ == "__main__":
    main()
