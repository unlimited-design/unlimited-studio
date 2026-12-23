"""Unlimited Studio · a local-first shot editor for Unlimited Motion."""
import argparse
import base64
import copy
import hashlib
import json
import mimetypes
import os
import re
import shutil
import socketserver
import sqlite3
import tempfile
import threading
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from studio_app import ROOT, ENGINE, require_engine, web
from studio_app.bridge import digest, ffmpeg, probe, retime, snapshot
from studio_app.cloud_config import configuration_errors, minimax_endpoint
from studio_app.engine import engine_run
from studio_app.tts import MINIMAX_MODEL
from unlimited_motion import __version__ as engine_version
from unlimited_motion.score import asset_path

SIZES = {"16:9": "1280:720", "9:16": "720:1280", "3:4": "720:960", "1:1": "960:960"}
DATA = Path(os.environ.get("UNLIMITED_STUDIO_HOME", Path.home() / ".unlimited-studio")).expanduser().resolve()
QUEUE = ThreadPoolExecutor(max_workers=1)
LOCK = threading.RLock()
TASKS = {}
SAMPLES = [
    ("courier", "提灯信使", "animal", "越过山口", "last-light", "assets/cast/courier.svg", "docs/media/last-light.mp4"),
    ("wayfinder", "山口旅人", "human", "停步招手", "mountain-greeting", "assets/cast/wayfinder.svg", "docs/media/mountain-greeting.mp4"),
    ("dreamer", "插袋少年", "human", "听见招呼", "sweet-dreams", "examples/sweet-dreams/contours.svg", "examples/sweet-dreams/dialogue/round-3.mp4"),
]


def ident():
    return uuid.uuid4().hex


def packed(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def title(text, limit=80):
    if not isinstance(text, str) or not 0 < len(text.strip()) <= limit:
        raise ValueError(f"请填写 1–{limit} 个字符")
    return text.strip()


def db():
    con = sqlite3.connect(DATA / "studio.sqlite", timeout=20)
    con.row_factory = sqlite3.Row
    return con


def put(con, kind, key, data):
    con.execute("INSERT INTO items VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET data=excluded.data",
                (kind, key, packed(data)))


def items(con, kind):
    return [json.loads(row[0]) for row in con.execute("SELECT data FROM items WHERE kind=? ORDER BY rowid", (kind,))]


def get(con, kind, key):
    row = con.execute("SELECT data FROM items WHERE kind=? AND id=?", (kind, key)).fetchone()
    if not row:
        raise ValueError("找不到指定的项目或素材")
    return json.loads(row[0])


def shot(performance, name):
    return {"id": ident(), "performance": performance, "title": name, "tempo": 1.0, "amplitude": 1.0,
            "camera": "original", "caption": "", "voice": ""}


def read_spec(path, folder):
    spec = json.loads(path.read_text())
    for layer in spec["layers"]:
        ref = layer["asset"]
        if not ref.startswith("builtin:"):
            source = (path.parent / ref).resolve()
            data = source.read_bytes()
            local = hashlib.sha256(data).hexdigest() + ".svg"
            (folder / local).write_bytes(data)
            layer["asset"] = local
    return spec


def init():
    if not (ENGINE / "scripts/motion").is_file():
        raise SystemExit("找不到 Unlimited Motion。请在其旁边安装 Studio，或设置 UNLIMITED_MOTION_ROOT。")
    DATA.mkdir(parents=True, exist_ok=True)
    for name in ("assets", "plates", "cache", "exports"):
        (DATA / name).mkdir(exist_ok=True)
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS items(kind TEXT,id TEXT,data TEXT,PRIMARY KEY(kind,id))")
        if con.execute("SELECT 1 FROM items WHERE kind='project' LIMIT 1").fetchone():
            return
        for key, name, kind, perf, example, art, video in SAMPLES:
            folder = DATA / "assets" / key
            folder.mkdir(exist_ok=True)
            base = ENGINE / "examples" / example
            shutil.copyfile(ENGINE / art, folder / "actor.svg")
            shutil.copyfile(base / "rig.json", folder / "rig.json")
            path = base / ("dialogue/round-3.json" if key == "dreamer" else "take.json")
            take = read_spec(path, DATA / "plates")
            put(con, "actor", key, {"id": key, "name": name, "kind": kind, "preview": key})
            put(con, "performance", key, {"id": key, "actor": key, "name": perf, "take": take,
                                          "preview": key, "saved": False})
        courier = dict(shot("courier", "穿过山口"), caption="最后一束光，越过山口。")
        greeting = dict(shot("wayfinder", "山间相遇"), caption="信到了。")
        put(con, "project", "last-light", {"id": "last-light", "name": "山口来信", "revision": 1,
                                           "shots": [courier, greeting]})


def voices():
    data = json.loads(os.environ.get("MINIMAX_VOICES_JSON") or "{}")
    if not isinstance(data, dict):
        raise ValueError("MINIMAX_VOICES_JSON 应为名称到音色 ID 的映射")
    return data


def library(con):
    return {"actors": items(con, "actor"), "performances": [
        {**{k: v for k, v in p.items() if k != "take"}, "duration": p["duration"] if p.get("media") else p["take"]["score"][-1]["t"]}
        for p in items(con, "performance")], "projects": items(con, "project"),
        "exports": items(con, "export")[::-1], "voices": list(voices()) if os.environ.get("MINIMAX_API_KEY") else []}


def validate_shot(con, s):
    performance = get(con, "performance", s["performance"])
    if performance.get("media") and (s["amplitude"] != 1 or s["camera"] != "original"):
        raise ValueError("视频片段只支持调速、字幕和配音，不能修改骨骼和机位")
    title(s["title"])
    if not re.fullmatch(r"[0-9a-f]{32}", s["id"]):
        raise ValueError("无效的镜头 ID")
    for key, low, high in [("tempo", .5, 2), ("amplitude", 0, 1.5)]:
        if type(s[key]) not in (int, float) or not low <= s[key] <= high:
            raise ValueError("速度或幅度超出范围")
    if s["camera"] not in ("original", "locked") or not isinstance(s["caption"], str) or len(s["caption"]) > 300:
        raise ValueError("镜头参数无效")
    if not isinstance(s.get("voice", ""), str) or len(s.get("voice", "")) > 100:
        raise ValueError("音色无效")


def edit_take(source, s):
    take = copy.deepcopy(source)
    speed, gain = s["tempo"], s["amplitude"]
    for row in take["score"]:
        row["t"] /= speed
        row["gesture"] *= gain
        if s["camera"] == "locked":
            row["camera"], row["zoom"] = take["score"][0]["camera"], take["score"][0]["zoom"]
    for keys in take.get("bone_tracks", {}).values():
        for point in keys:
            point[0] /= speed
            point[1] *= gain
    for point in take.get("wrist_track", {}).get("keys", []):
        point[0] /= speed
    for rule in take.get("clearances", []):
        if "during" in rule:
            rule["during"] = [x / speed for x in rule["during"]]
    if "beacon" in take:
        for key in ("time", "rise"):
            take["beacon"][key] /= speed
    return take


def add_generated(con, payload):
    aid = ident()
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        folder = Path(tmp) / aid
        folder.mkdir()
        info = snapshot(payload["run"], folder)
        con.execute("BEGIN IMMEDIATE")
        project = get(con, "project", payload["id"])
        if project["revision"] != payload["revision"]:
            raise ValueError("工程已更新，请刷新后重试")
        if len(project["shots"]) >= 64:
            raise ValueError("每个工程最多支持 64 镜")
        name = info["name"]
        put(con, "actor", aid, dict(id=aid, name=name, kind=info.pop("kind"), preview=aid))
        put(con, "performance", aid, dict(info, id=aid, actor=aid, preview=aid, saved=False))
        project["shots"].append(shot(aid, name))
        project["revision"] += 1
        put(con, "project", project["id"], project)
        folder.rename(DATA / "assets" / aid)
    return dict(id=aid, project=project["id"], revision=project["revision"], media=info["media"])


def render(con, s):
    p = get(con, "performance", s["performance"])
    assets = DATA / "assets" / p["actor"]
    if p.get("media"):
        take = None
        inputs = ["clip-v1", digest(assets / "preview.mp4"), s["tempo"]]
    else:
        take = edit_take(p["take"], s)
        if take.get("background") == "transparent":
            # Only the timeline copy is opaque. Keep the source and its hash intact.
            take = dict(take, background="dark", ground_shadow=False)
        files = [assets / name for name in ("actor.svg", "rig.json", "matte.png") if (assets / name).is_file()]
        files.extend(asset_path(layer["asset"], DATA / "plates") for layer in take["layers"])
        inputs = ["motion-2", engine_version, p["actor"], take, *map(digest, files)]
    key = hashlib.sha256(packed(inputs).encode()).hexdigest()
    dest = DATA / "cache" / key
    if not (dest / "film.mp4").is_file():
        with tempfile.TemporaryDirectory(dir=dest.parent) as work:
            stage = Path(work) / "stage"
            if take is None:
                stage.mkdir()
                retime(assets / "preview.mp4", stage, s["tempo"])
            else:
                shutil.copytree(assets, stage, ignore=shutil.ignore_patterns("preview.mp4", "poster.jpg"))
                for layer in take["layers"]:
                    if not layer["asset"].startswith("builtin:"):
                        shutil.copyfile(DATA / "plates" / layer["asset"], stage / layer["asset"])
                (stage / "take.json").write_text(packed(take))
                (stage / "state.json").write_text('{"version":1,"stage":"bound"}')
                engine_run(["finish", "--auto", "--job", stage])
            ffmpeg("-i", stage / "film.mp4", "-frames:v", "1", "-vf", "scale=480:-2", stage / "poster.jpg")
            stage.rename(dest)
    return key, take


def speech(text, voice, out):
    errors = configuration_errors(["MINIMAX_API_KEY"])
    if errors:
        raise ValueError(" ".join(errors))
    key = os.environ["MINIMAX_API_KEY"].strip()
    voice_id = voices().get(voice)
    if not voice_id:
        raise ValueError("所选音色未在当前环境配置")
    payload = {"model": MINIMAX_MODEL, "text": text, "stream": False, "output_format": "hex",
               "voice_setting": {"voice_id": voice_id, "speed": 1, "vol": 1, "pitch": 0},
               "audio_setting": {"format": "mp3", "sample_rate": 32000, "channel": 1}}
    try:
        with requests.post(minimax_endpoint(), json=payload, headers={"Authorization": "Bearer " + key},
                           timeout=(10, 90), allow_redirects=False) as resp:
            if resp.status_code != 200:
                raise ValueError(f"MiniMax 配音失败，HTTP {resp.status_code}")
            reply = resp.json()
    except requests.RequestException:
        raise ValueError("MiniMax 配音请求失败，请检查网络和服务状态") from None
    if reply.get("base_resp", {}).get("status_code") != 0 or not reply.get("data", {}).get("audio"):
        raise ValueError("MiniMax 配音失败，请核对音色授权与账户状态")
    out.write_bytes(bytes.fromhex(reply["data"]["audio"]))


def stamp(seconds):
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def export(con, project):
    if not project["shots"]:
        raise ValueError("工程至少需要一个镜头")
    size = SIZES[project.get("aspect", "16:9")]
    eid = ident()
    with tempfile.TemporaryDirectory(dir=DATA / "exports") as tmp:
        folder = Path(tmp)
        chunks, captions, manifest, offset = [], [], [], 0
        for i, s in enumerate(project["shots"]):
            key, take = render(con, s)
            movie = DATA / "cache" / key / "film.mp4"
            info = probe(movie)
            duration = float(info["format"]["duration"])
            inputs = ["-i", movie]
            voice = s.get("voice")
            if voice and s["caption"].strip():
                audio = folder / f"voice-{i}.mp3"
                speech(s["caption"], voice, audio)
                if float(probe(audio)["format"]["duration"]) > duration + .05:
                    raise ValueError(f"第 {i+1} 镜台词长于画面，请放慢镜头或缩短台词")
                inputs.extend(["-i", audio])
            elif any(st["codec_type"] == "audio" for st in info["streams"]):
                pass
            else:
                inputs.extend(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
            chunk = folder / f"shot-{i}.mp4"
            ffmpeg(*inputs, "-map", "0:v:0", "-map", "1:a:0" if len(inputs) > 2 else "0:a:0",
                   "-vf", f"scale={size}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={size}:(ow-iw)/2:(oh-ih)/2,setsar=1",
                   "-r", 24, "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-af", "apad",
                   "-ar", 48000, "-ac", 2, "-c:a", "aac", "-t", duration, chunk)
            chunks.append("file '" + chunk.name + "'")
            if s["caption"].strip():
                captions.append(f"{len(captions)+1}\n{stamp(offset)} --> {stamp(offset+duration)}\n{s['caption'].strip()}\n")
            manifest.append({"shot": s, "render": key, "actor": get(con, "performance", s["performance"])["actor"], "take": take})
            offset += duration
        (folder / "clips.txt").write_text("\n".join(chunks))
        inputs = ["-f", "concat", "-safe", "1", "-i", folder / "clips.txt"]
        tracks = ["-map", "0:v", "-map", "0:a", "-c", "copy"]
        if captions:
            (folder / "captions.srt").write_text("\n".join(captions))
            inputs.extend(["-i", folder / "captions.srt"])
            tracks.extend(["-map", "1:s", "-c:s", "mov_text", "-disposition:s:0", "default"])
        ffmpeg(*inputs, *tracks, "-movflags", "+faststart", folder / "film.mp4")
        record = {"id": eid, "project": project["id"], "name": project["name"],
                  "revision": project["revision"], "duration": round(offset, 2), "count": len(chunks)}
        (folder / "project.json").write_text(packed({"project": project, "shots": manifest}))
        for path in list(folder.iterdir()):
            if path.name not in ("film.mp4", "project.json", "captions.srt"):
                path.unlink()
        folder.rename(DATA / "exports" / eid)
    put(con, "export", eid, record)
    return record


def import_actor(con, payload):
    name = title(payload["name"])
    kind = payload["kind"]
    if kind not in ("animal", "human", "object"):
        raise ValueError("未知的角色类型")
    data = base64.b64decode(payload["data"], validate=True)
    suffix = payload["suffix"].lower()
    if suffix not in ("svg", "png", "jpg", "jpeg") or not 0 < len(data) <= 12 * 1024**2:
        raise ValueError("请上传 12 MB 以内的 SVG、PNG 或 JPEG")
    aid = ident()
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        work = Path(tmp)
        art = work / ("source." + suffix)
        art.write_bytes(data)
        job = work / "job"
        # Fit a new asset exactly once and keep the matte alongside the fitted rig.
        engine_run(["make", "--svg" if suffix == "svg" else "--image", art, "--kind", kind,
                    "--job", job, "--auto"])
        folder = DATA / "assets" / aid
        folder.mkdir()
        for file in ("actor.svg", "rig.json", "matte.png", "state.json"):
            if (job / file).is_file():
                shutil.copyfile(job / file, folder / file)
        spec = read_spec(job / "take.json", DATA / "plates")
        ffmpeg("-i", job / "film.mp4", "-frames:v", "1", "-vf", "scale=480:-2", folder / "poster.jpg")
        shutil.copyfile(job / "film.mp4", folder / "preview.mp4")
    put(con, "actor", aid, {"id": aid, "name": name, "kind": kind, "preview": aid})
    put(con, "performance", aid, {"id": aid, "name": "初始表演", "actor": aid, "take": spec,
                                  "preview": aid, "saved": False})
    return {"id": aid}


def perform_job(op, payload, tid):
    try:
        with db() as con:
            if op == "export":
                result = export(con, payload)
            elif op == "add-generated":
                result = add_generated(con, payload)
            elif op == "import":
                result = import_actor(con, payload)
            else:
                s = payload["shot"]
                validate_shot(con, s)
                if op == "save-performance" and get(con, "performance", s["performance"]).get("media"):
                    raise ValueError("视频片段不能收藏为骨骼表演")
                key, take = render(con, s)
                result = {"preview": key}
                if op == "save-performance":
                    pid = ident()
                    origin = get(con, "performance", s["performance"])
                    put(con, "performance", pid, {"id": pid, "name": title(payload["name"]), "actor": origin["actor"],
                                                   "take": take, "preview": key, "saved": True})
                    result["id"] = pid
        status = {"status": "done", "result": result}
    except Exception as exc:
        status = {"status": "error", "error": str(exc)}
    with LOCK:
        TASKS[tid] = status


def command(body):
    op = body["op"]
    with LOCK, db() as con:
        if op in ("new-project", "duplicate"):
            pid = ident()
            shots = []
            aspect = body.get("aspect", "16:9")
            if op == "duplicate":
                origin = get(con, "project", body["id"])
                shots = origin["shots"]
                aspect = origin.get("aspect", "16:9")
                shots = [dict(s, id=ident()) for s in shots]
            if aspect not in SIZES:
                raise ValueError("无效的画幅")
            p = {"aspect": aspect, "id": pid, "name": title(body["name"]), "revision": 1, "shots": shots}
            put(con, "project", pid, p)
            return p
        if op == "save":
            p = get(con, "project", body["id"])
            if body["revision"] != p["revision"]:
                raise ValueError("工程已被其他窗口更新，请刷新后重试")
            shots = body["shots"]
            if not isinstance(shots, list) or len(shots) > 64 or len(set(s["id"] for s in shots)) != len(shots):
                raise ValueError("镜头列表无效，最多支持 64 镜")
            for s in shots:
                validate_shot(con, s)
            aspect = body.get("aspect", p.get("aspect", "16:9"))
            if aspect not in SIZES:
                raise ValueError("无效的画幅")
            p.update(aspect=aspect, name=title(body["name"]), shots=shots, revision=p["revision"]+1)
            put(con, "project", p["id"], p)
            return p
        if op not in ("export", "preview", "save-performance", "import", "add-generated"):
            raise ValueError("未知操作")
        if op == "export":
            p = get(con, "project", body["id"])
            if body["revision"] != p["revision"]:
                raise ValueError("工程已更新，请刷新后导出")
            payload = p
        else:
            payload = body
        tid = ident()
        TASKS[tid] = {"status": "running"}
        QUEUE.submit(perform_job, op, payload, tid)
        return {"task": tid}


class StudioServer(ThreadingHTTPServer):
    def server_bind(self):
        # The workbench binds a numeric loopback address. Avoid a blocking
        # reverse DNS lookup before the local health check can run.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class HTTP(web.StudioHandler):
    def parse_request(self):
        if not super().parse_request():
            return False
        if self.request_version == "HTTP/1.0":
            self.protocol_version = "HTTP/1.0"
            self.close_connection = True
        return True

    def log_message(self, fmt, *args):
        pass

    def reply(self, code, msg):
        data = packed(msg).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get("Host") in self.server.allowed

    def do_POST(self):
        expected = "http://" + self.headers.get("Host", "")
        if not self.valid_host() or self.headers.get("Origin", expected) != expected:
            return self.reply(403, {"error": "只接受本机 Studio 请求"})
        if self.path != "/api/command":
            return super().do_POST()
        if self.headers.get_content_type() != "application/json":
            return self.reply(400, {"error": "无效的请求"})
        try:
            count = int(self.headers.get("Content-Length", "0"))
            if not 0 < count <= 17 * 1024**2:
                raise ValueError("请求过大或没有内容")
            self.reply(200, command(json.loads(self.rfile.read(count))))
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
            self.reply(400, {"error": str(exc)})

    def do_GET(self):
        if not self._local_request():
            return
        if not self.valid_host():
            return self.reply(403, {"error": "无效的主机名"})
        url = urlsplit(self.path)
        path = url.path
        # Bookmarks made before the editor moved still open the import dialog.
        if path in ("/", "/index.html") and url.query:
            clip = parse_qs(url.query).get("clip")
            if clip:
                self.send_response(302)
                self.send_header("Location", "/editor?" + urlencode({"clip": clip[0]}))
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
        if path == "/api/library":
            with db() as con:
                return self.reply(200, library(con))
        if re.fullmatch(r"/api/task/[a-f0-9]{32}", path):
            with LOCK:
                return self.reply(200, TASKS.get(path.split("/")[-1], {"status": "error", "error": "任务不存在"}))
        target = None
        if path == "/editor":
            target = ROOT / "web" / "index.html"
        elif path in ("/style.css", "/app.js"):
            target = ROOT / "web" / path[1:]
        m = re.fullmatch(r"/media/([a-z0-9-]+)/(poster.jpg|film.mp4|project.json|captions.srt)", path)
        if m:
            key, name = m.groups()
            sample = next((s for s in SAMPLES if s[0] == key), None)
            if sample and name in ("poster.jpg", "film.mp4"):
                target = ENGINE / sample[-1] if name == "film.mp4" else ROOT / "web" / (key + ".jpg")
            elif len(key) == 64 and name in ("poster.jpg", "film.mp4"):
                target = DATA / "cache" / key / name
            elif len(key) == 32:
                target = DATA / "exports" / key / name
                if not target.exists() and name in ("poster.jpg", "film.mp4"):
                    target = DATA / "assets" / key / ("preview.mp4" if name == "film.mp4" else name)
        if target is None and not path.startswith("/media/"):
            return super().do_GET()
        if not target or not target.is_file():
            return self.reply(404, {"error": "文件不存在"})
        self.send_file(target)

    def send_file(self, path):
        size = path.stat().st_size
        start, end = 0, size - 1
        requested = self.headers.get("Range")
        if requested:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", requested)
            if match and any(match.groups()):
                first, last = match.groups()
                if first:
                    start = int(first)
                    end = min(int(last), end) if last else end
                else:
                    start = max(0, size - int(last))
            else:
                start = size
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
        self.send_response(206 if requested else 200)
        if requested:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if path.parent == ROOT / "web":
            self.send_header("Cache-Control", "no-cache")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", mimetypes.guess_type(str(path))[0] or "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            with path.open("rb") as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = stream.read(min(remaining, 256 * 1024))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    ap = argparse.ArgumentParser(description="Unlimited Studio")
    ap.add_argument("--open", action="store_true", help="启动后打开默认浏览器")
    ap.add_argument("--host", choices=("localhost", "127.0.0.1"), default="127.0.0.1", help="仅监听本机回环地址")
    ap.add_argument("--port", type=int, default=7816)
    args = ap.parse_args()
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        ap.error("Studio 需要 FFmpeg 和 ffprobe 进行合片")
    return serve(args.port, args.open)


def serve(port, launch=False):
    require_engine()
    web.load_env()
    init()
    web.RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    web._load_persisted_jobs()
    server = StudioServer(("127.0.0.1", port), HTTP)
    port = server.server_address[1]
    server.allowed = {f"{host}:{port}" for host in ("localhost", "127.0.0.1")}
    address = f"http://127.0.0.1:{port}"
    print(f"Unlimited Studio · {address}", flush=True)
    if launch:
        webbrowser.open(address)
    with server:
        server.serve_forever()
    return 0


if __name__ == "__main__":
    main()
