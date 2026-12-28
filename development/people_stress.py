"""Run with the app Python, ffmpeg, built viewer, Node Playwright and Chrome.

Run python development/people_stress.py [path/to/viewer/dist] from the repo root.
Uses 5k generated MP4s, 50k face observations, 20k voice observations, 100 tags.
Model inference and automatic search publication are disabled. A concurrent
writer publishes synthetic face evidence while the browser switches clips.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ditnotes.server import create_server  # noqa: E402
from ditnotes.project_store import ProjectStore  # noqa: E402
from tests.test_metadata_api import Backend  # noqa: E402


def fixture(root):
    project = root / "Ingests"
    notes = project / "_DIT_NOTES"
    notes.mkdir(parents=True)
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=steelblue:s=320x180:r=24:d=8",
            "-c:v",
            "libx264",
            "-movflags",
            "faststart",
            root / "sample.mp4",
            "-frames:v",
            "1",
            notes / "sample.jpg",
        ],
        check=True,
    )
    data = (root / "sample.mp4").read_bytes()
    identity = dict(id="a" * 32, name="Ingests", schema_version=1)
    (notes / "project.json").write_text(json.dumps(identity))
    assets = []
    for i in range(5000):
        path = project / f"202612{i//200+1:02}/Card-{i//100:03}/DCIM/Scene{i:04}.mp4"
        path.parent.mkdir(exist_ok=True, parents=True)
        video = data + struct.pack(">I4sI", 12, b"free", i)
        path.write_bytes(video)
        rel = str(path.relative_to(project))
        assets.append(
            dict(
                id=f"asset_{i:032x}",
                content_id=hashlib.sha256(video).hexdigest(),
                name=path.name,
                duration=8,
                relative_path=rel,
                size=len(video),
                poster_url="/notes/sample.jpg",
                media_url="/media/" + rel,
                original_url="/media/" + rel,
                highlights=[],
                tracks=[],
                transcript=[],
                metadata={},
                kind="video",
                status="ready",
            )
        )
    (notes / "catalog.json").write_text(
        json.dumps(dict(schema_version=1, inventory_revision="1", project=identity, assets=assets))
    )
    db = notes / "project.sqlite3"
    with ProjectStore(db, identity["id"]) as store:
        conn = store.db
        tags = [(store._tag_id(f"station {i}"), f"station {i}", f"Station {i}", i) for i in range(100)]
        conn.executemany(
            "INSERT INTO tag_vocabulary(id,canonical_key,name,created_at) VALUES(?,?,?,?)", tags
        )
        conn.executemany(
            "INSERT INTO asset_tags VALUES(?,?,?)",
            (
                (a["content_id"], tags[(i + j) % 100][0], j)
                for i, a in enumerate(assets)
                if i % 4
                for j in range(3)
            ),
        )
        for table, profiles, label, n in [
            ("faces", "face_profiles", "Face", 400),
            ("people", "profiles", "Voice", 160),
        ]:
            ids = [label.lower() + f"_{i:032x}" for i in range(n)]
            vectors = [
                json.dumps([int(i == j) for j in range(n)], separators=(",", ":")) for i in range(n)
            ]
            conn.executemany(
                f"INSERT INTO {table} VALUES(?,?,NULL,?)",
                ((ids[i], f"{label} {i:03}", i) for i in range(n)),
            )
            conn.executemany(
                f"INSERT INTO {profiles} VALUES(?,'fixture',?,?,10)",
                ((ids[i], n, vectors[i]) for i in range(n)),
            )
            if table == "faces":
                conn.executemany(
                    """INSERT INTO face_observations VALUES(
                    ?,?,?,?,'fixture',?,?,'[0,0,30,30]','sample.jpg','sample.jpg',?,1,'{}',1,'matched','[]',0)""",
                    (
                        (
                            f"f{i}-{j}",
                            a["content_id"],
                            0.5 + 0.65 * j,
                            ids[k],
                            n,
                            vectors[k],
                            f"d{i}-{j}",
                        )
                        for i, a in enumerate(assets)
                        for j in range(10)
                        for k in [(i + j % 2) % n]
                    ),
                )
            else:
                conn.executemany(
                    """INSERT INTO observations VALUES(
                    ?,?,'S1',?,?,?,'fixture',?,?,1,'{}',1,'matched','[]',0)""",
                    (
                        (f"v{i}-{j}", a["content_id"], j * 2, j * 2 + 1.9, ids[i % n], n, vectors[i % n])
                        for i, a in enumerate(assets)
                        for j in range(4)
                    ),
                )
        conn.commit()
        store.ensure_unified_people()
    return project, db, assets[0]["content_id"]


def publish(db, stop, commits):
    with ProjectStore(db) as store:
        conn = store.db
        content = conn.execute("SELECT content_id FROM face_observations WHERE id='f4999-0'").fetchone()[
            0
        ]
        while not stop.is_set():
            n = len(commits)
            fid = f"new_face_{n}"
            with store._transaction():
                conn.execute("INSERT INTO faces VALUES(?,?,NULL,?)", (fid, f"Guest {n}", time.time()))
                conn.execute(
                    """INSERT INTO face_observations
                    SELECT ?,content_id,seconds,?,model_revision,dimension,embedding,bbox,
                    frame_ref,crop_ref,?,quality,quality_components,enrolled,status,candidates,created_at
                    FROM face_observations WHERE id='f4999-0'""",
                    (fid, fid, fid),
                )
                store.ensure_unified_people()
                store.set_asset_tags(
                    content, [f"Station {n%100}"], store.asset_tags(content)["revision"]
                )
                time.sleep(0.08)
            commits.append(store.edit_revision)
            stop.wait(0.32)


def main():
    with tempfile.TemporaryDirectory() as tmp, patch("ditnotes.server.SearchBackend", Backend), patch(
        "ditnotes.metadata_api.MetadataAPI._loop", return_value=None
    ):
        root = Path(tmp).resolve()
        tool = root / "tool"
        shutil.copytree(sys.argv[1] if len(sys.argv) > 1 else ROOT / "viewer/dist", tool / "viewer/dist")
        project, db, content = fixture(root)

        def start(port=0):
            server = create_server(project, port, tool)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            return server

        server = start()
        port = server.server_port
        base = f"http://127.0.0.1:{port}"
        commits = []
        stop = threading.Event()
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            for query in ["content_id=" + content, "summary=1", "content_id=" + content]:
                t = time.monotonic()
                with urlopen(base + "/api/people/review?" + query, timeout=15) as response:
                    body = response.read()
                data = json.loads(body)
                print(
                    query.split("=")[0],
                    round(1000 * (time.monotonic() - t)),
                    "ms",
                    len(body),
                    "bytes",
                    len(data["people"]),
                    "people",
                )
                assert len(data["people"]) == (560 if query == "summary=1" else 3)
            with sqlite3.connect(db) as lock:
                lock.execute("BEGIN IMMEDIATE")
                time.sleep(2)
                t = time.monotonic()
                with urlopen(base + "/api/people/review?content_id=" + content, timeout=2) as response:
                    assert len(json.load(response)["people"]) == 3
                print("People read while holding write lock", round(1000 * (time.monotonic() - t)), "ms")
            lock.close()
            writer = pool.submit(publish, db, stop, commits)
            with subprocess.Popen(
                ["node", ROOT / "development/people_stress.cjs", base],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            ) as browser:
                for line in browser.stdout:
                    if line.strip() == "STOP":
                        server.shutdown()
                        server.server_close()
                        server = None
                    elif line.strip() == "START":
                        server = start(port)
                    else:
                        print(line.rstrip())
                        continue
                    print("OK", file=browser.stdin, flush=True)
                assert browser.wait(timeout=15) == 0
            stop.set()
            writer.result()
            print("Concurrent enrollments", len(commits), "latest edit revision", commits[-1])
            assert len(commits) > 1 and commits[0] < commits[-1]
            with urlopen(base + "/api/people/review?summary=1", timeout=10) as response:
                people = json.load(response)["people"]
                assert len(people) == 560 + len(commits)
                assert any(p["name"] == "River" for p in people)
            with ProjectStore(db) as store:
                expected = store._human_id("face", f"face_{104:032x}")
                assert (
                    store.db.execute("SELECT id FROM unified_people WHERE name='River'").fetchone()[0]
                    == expected
                )
                assert store.db.execute(
                    "SELECT count(*) FROM unified_people WHERE name LIKE 'Guest %'"
                ).fetchone()[0] == len(commits)
        finally:
            stop.set()
            pool.shutdown()
            if server:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    main()
