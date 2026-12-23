import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio_app import web


class VideoDeleteTest(unittest.TestCase):
    def test_legacy_media_is_rebased_in_a_copied_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "studio_jobs" / "sample"
            folder.mkdir(parents=True)
            (folder / "film.mp4").write_bytes(b"test")
            (folder / "evidence.json").write_text("{}")
            queue = folder.parent / "jobs.json"
            queue.write_text(json.dumps([dict(id="sample", status="ok",
                                               mp4_url="/media/studio_jobs/sample/film.mp4")]))
            with patch.object(web, "_JOBS", {}), patch.object(web, "_JOBS_FILE", queue), \
                    patch.object(web, "RUNS_ROOT", root):
                web._load_persisted_jobs()
                self.assertEqual(web._JOBS["sample"]["mp4_url"], "/generated/studio_jobs/sample/film.mp4")
                self.assertEqual(web._visible_video(web._JOBS["sample"])["status"], "ok")
                self.assertEqual(web._scan_runs()[0]["mp4_url"], web._JOBS["sample"]["mp4_url"])

    def test_move_restore(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(web, 'RUNS_ROOT', Path(tmp).resolve()):
            folder = web.RUNS_ROOT / 'sample'
            folder.mkdir()
            video = folder / 'film.mp4'
            video.write_bytes(b'test')
            (folder / 'evidence.json').write_text('{}')
            url = web._scan_runs()[0]['mp4_url']
            for invalid in ['/generated/sample/../sample/film.mp4', '/generated/sample/evidence.json']:
                with self.assertRaises(ValueError):
                    web._move_video(invalid)
            web._move_video(url)
            self.assertEqual(web._scan_runs(), [])
            self.assertIsNone(web._visible_video(dict(mp4_url=url))['mp4_url'])
            web._move_video(url, True)
            self.assertEqual(video.read_bytes(), b'test')
            self.assertEqual(len(web._scan_runs()), 1)
