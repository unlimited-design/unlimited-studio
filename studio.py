"""Unlimited Studio local generation and library server."""
import argparse
import re
import shutil
import socketserver
import webbrowser
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from studio_app import require_engine, web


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

    def _local_request(self):
        if self.headers.get("Host") not in self.server.allowed:
            self.close_connection = True
            self._send_json({"error": "无效的主机名"}, status=403)
            return False
        return super()._local_request()

    def do_GET(self):
        if not self._local_request():
            return
        url = urlsplit(self.path)
        path = url.path
        clip = parse_qs(url.query).get("clip")
        if path == "/editor" or (path in ("/", "/index.html") and clip):
            self.send_response(302)
            self.send_header("Location", "/library" + ("?" + urlencode({"run": clip[0]}) if clip else ""))
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        # Keep existing export links readable without loading the old project database.
        if path.startswith("/media/"):
            match = re.fullmatch(r"/media/([0-9a-f]{32})/(film.mp4|project.json|captions.srt)", path)
            if match:
                target = web.RUNS_ROOT.parent / "exports" / match[1] / match[2]
                if target.resolve() == target and target.is_file():
                    return self._serve_file_with_range(target)
            self.send_error(404)
            return
        return super().do_GET()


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
