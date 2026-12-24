import base64
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import wave

from PIL import Image

from studio_app import paper_portrait as pp, web


class PaperPortraitTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict("os.environ", OPENROUTER_API_KEY="creative-test-key")
        env.start()
        self.addCleanup(env.stop)
        im = io.BytesIO()
        Image.new('RGB', (10, 10), '#357177').save(im, 'PNG')
        self.raw = im.getvalue()
        self.body = dict(note='private note', provider=pp.llm.PROVIDER, cloud_consent=True,
                         image_b64=base64.b64encode(self.raw).decode())
        self.receipt = dict(provider=pp.llm.PROVIDER, requested_model=pp.llm.MODEL_ID,
                            actual_model=pp.llm.MODEL_ID, finish_reason='stop')
        self.profile = {key: values[0] for key, values in pp.STYLE.items()}
        self.profile.update({key: '#775599' for key in pp.COLORS})
        self.profile.update(glasses='round', hair='short', outfit='hoodie')
        self.art = pp._ART.read_text()
        self.enqueue = Mock(return_value={'id': 'creative-test', 'status': 'running'})

    def test_invalid_starts(self):
        for change in [dict(cloud_consent=False), dict(provider='other'), dict(note='x'*401),
                       dict(image_b64='bad'), dict(note=[])]:
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                pp.draft_action('start', dict(self.body, **change))
        for data in [[], {}, {'token': []}]:
            with self.assertRaises(ValueError):
                pp.draft_action('preview', data)

    def test_allowlisted_design_and_exact_model(self):
        for bad in [dict(no_face=True), dict(self.profile, pin='</svg>'), dict(self.profile, iris='url(x)')]:
            with self.assertRaises(ValueError):
                pp._validated(bad)
        data = json.dumps(dict(self.profile, extra='<script>'))
        with patch.object(pp.llm, 'chat_complete', return_value=(data, self.receipt)):
            self.assertEqual(pp.design(self.raw, '')[0], self.profile)
        for change in [dict(provider='other'), dict(actual_model='other'), dict(finish_reason='length')]:
            with patch.object(pp.llm, 'chat_complete', return_value=(data, dict(self.receipt, **change))):
                with self.assertRaises(RuntimeError):
                    pp.design(self.raw, '')

    def draft(self, failure=None):
        with patch.object(pp, 'design', return_value=(self.profile, self.receipt), side_effect=failure):
            key = pp.draft_action('start', self.body)['token']
            self.addCleanup(pp._forget, key)
            for _ in range(500):
                with pp._LOCK:
                    if pp._DRAFTS[key]['status'] != 'drawing':
                        return dict(token=key)
                time.sleep(.02)
        self.fail('worker timeout')

    def test_preview_confirm_share_and_deduplicate(self):
        key = self.draft()
        sha = pp._DRAFTS[key['token']]['sha']
        confirm = dict(key, sha=sha, confirmed=True)
        with self.assertRaises(ValueError):
            pp.draft_action('confirm', confirm)
        result = pp.draft_action('preview', key)
        self.assertEqual(result['status'], 'ready')
        self.assertEqual(pp.llm.sha256_text(result['svg']), sha)
        self.assertNotIn('profile', result)
        film = dict(key, sha=sha, scene='plum', motion='nod', share=True, svg='untrusted')
        with self.assertRaises(ValueError):
            pp.submit(film, self.enqueue)
        for change in [dict(sha='stale'), dict(confirmed=1)]:
            with self.assertRaises(ValueError):
                pp.draft_action('confirm', dict(confirm, **change))
        pp.draft_action('confirm', confirm)
        for change in [dict(scene='bad'), dict(motion=[]), dict(share=1), dict(sha='stale')]:
            with self.assertRaises(ValueError):
                pp.submit(dict(film, **change), self.enqueue)
        self.enqueue.assert_not_called()
        self.assertEqual(pp.submit(film, self.enqueue), pp.submit(film, self.enqueue))
        self.enqueue.assert_called_once()
        cfg, frozen = self.enqueue.call_args.kwargs['portrait']
        self.assertEqual(frozen['svg'], result['svg'])
        self.assertEqual(cfg['portrait_sha256'], sha)
        for secret in [key['token'], self.body['note'], self.body['image_b64'], 'hairColor', 'untrusted']:
            self.assertNotIn(secret, json.dumps([cfg, self.enqueue.call_args.args]))
        pp.submit(dict(film, scene='night'), self.enqueue)
        self.assertEqual(self.enqueue.call_count, 2)
        pp.draft_action('discard', key)
        with self.assertRaises(ValueError):
            pp.submit(film, self.enqueue)

    def test_voice_preflight_and_separate_consent(self):
        self.assertEqual(pp.draft_action('preflight', {}), {'services': [], 'errors': []})
        self.assertEqual(pp._voice_request({}), ('none', ''))
        with patch.dict('os.environ', MINIMAX_API_KEY=''):
            report = pp.draft_action('preflight', {'tts': 'minimax'})
            self.assertIn('MINIMAX_API_KEY', str(report['errors']))
            self.assertFalse(report['services'][0]['image'])
            self.assertIn('角色台词', report['services'][0]['data'])
        with patch('motion.speaker_rig.portrait_speech_drive', create=True):
            report = pp.draft_action('preflight', {'tts': 'edge'})
            self.assertEqual(report['errors'], [])
            self.assertEqual([s['id'] for s in report['services']], ['edge'])
            self.assertFalse(report['services'][0]['image'])
            req = dict(tts='edge', dialogue='你好', cloud_consent=True, approved_services=['edge'])
            for change in [dict(cloud_consent=1), dict(approved_services=['creative']),
                           dict(approved_services=['edge','minimax']), dict(tts='none'),
                           dict(tts='unknown'), dict(dialogue='！'), dict(dialogue=[]),
                           dict(dialogue=' '), dict(dialogue='呀'*61)]:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    pp._voice_request(dict(req, **change))

    @patch('motion.speaker_rig.portrait_speech_drive', create=True)
    @patch.dict('os.environ', MINIMAX_API_KEY='test-value', MINIMAX_REGION='cn')
    def test_voice_reuses_confirmed_drawing_and_keeps_text_private(self, _drive):
        key = self.draft()
        proof = pp.draft_action('preview', key)
        body = dict(key, sha=proof['sha'], scene='plum', motion='blink', share=True,
                    dialogue='private text', tts='edge', cloud_consent=True, approved_services=['edge'])
        with self.assertRaises(ValueError):
            pp.submit(body, self.enqueue)
        pp.draft_action('confirm', dict(key, sha=proof['sha'], confirmed=True))
        with self.assertRaises(ValueError):
            pp.submit(dict(body, sha='stale'), self.enqueue)
        self.enqueue.assert_not_called()
        pp.submit(body, self.enqueue)
        pp.submit(dict(body, dialogue=' private text '), self.enqueue)
        self.enqueue.assert_called_once()
        cfg, frozen = self.enqueue.call_args.kwargs['portrait']
        self.assertEqual(frozen['dialogue'], body['dialogue'])
        self.assertEqual(frozen['svg'], proof['svg'])
        self.assertEqual(cfg['tts'], 'edge')
        self.assertNotIn(body['dialogue'], json.dumps([cfg, self.enqueue.call_args.args]))
        pp.submit(dict(body, dialogue='other line'), self.enqueue)
        pp.submit(dict(body, tts='minimax', approved_services=['minimax']), self.enqueue)
        self.assertEqual(self.enqueue.call_count, 3)
        with patch.object(pp, '_voice_track') as synth, self.assertRaisesRegex(RuntimeError, '确认版本'):
            pp.run('', dict(frozen, svg='changed'), cfg, None, Mock())
        synth.assert_not_called()

    @patch('motion.speaker_rig.portrait_speech_drive', create=True)
    def test_voice_track_uses_padded_clock_and_never_truncates(self, drive):
        audio = dict(words=[{'start':2.1, 'end':2.3}], duration=3, voice='v', speech_duration=.5)
        drive.return_value = [{'open':0}, {'open':.8}]
        with patch.object(pp.tts, 'synthesize_edge', return_value=audio) as edge, \
                patch.object(pp.tts, 'synthesize_minimax', return_value=audio) as mini:
            for engine, synth in [('edge',edge), ('minimax',mini)]:
                wav, poses, info = pp._voice_track(Path('.'), engine, '你好')
                self.assertEqual(synth.call_args.args, ('你好', wav))
                self.assertEqual(synth.call_args.kwargs['pad_head_s'], 2)
                self.assertEqual(synth.call_args.kwargs['pad_tail_s'], .25)
                drive.assert_called_with(wav, audio['words'], 12, fps=30)
                self.assertEqual(poses, drive.return_value)
                self.assertEqual(info['speaking_frames'], 1)
                self.assertNotIn('你好', str(info))
            edge.return_value = dict(audio, duration=12.01)
            with self.assertRaisesRegex(ValueError, '缩短'):
                pp._voice_track(Path('.'), 'edge', '你好')
            edge.side_effect = RuntimeError('private text')
            with self.assertRaisesRegex(RuntimeError, '在线配音失败') as error:
                pp._voice_track(Path('.'), 'edge', '你好')
            self.assertNotIn('private', str(error.exception))
            self.assertEqual(drive.call_count, 2)
            mini.assert_called_once()

    @unittest.skipUnless(shutil.which('ffmpeg'), 'requires ffmpeg')
    def test_mux_extends_audio_and_preserves_silent_contract(self):
        with tempfile.TemporaryDirectory() as td:
            film, wav = Path(td) / 'film.mp4', Path(td) / 'voice.wav'
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=1280x720:r=30:d=12',
                            '-c:v', 'libx264', '-preset', 'ultrafast', '-threads', '2', film], check=True)
            with wave.open(str(wav), 'wb') as audio:
                audio.setparams((1, 2, 24000, 0, 'NONE', ''))
                audio.writeframes(b'\x00\x10\x00\xf0'*12000)
            voiced = pp._mux(film, wav)
            pp.creative.verify_film(film)
            with self.assertRaises(RuntimeError):
                pp.creative.verify_film(voiced)
            with self.assertRaises(RuntimeError):
                pp.creative.verify_film(film, voiced=True)
            short = Path(td) / 'short.mp4'
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', film, '-i', wav,
                            '-c:v', 'copy', '-c:a', 'aac', short], check=True)
            with self.assertRaisesRegex(RuntimeError, '时长'):
                pp.creative.verify_film(short, voiced=True)
            with patch.object(pp.creative.shutil, 'which', return_value=None):
                self.assertEqual(pp.creative.verify_film(voiced, voiced=True), 'ffmpeg-decode')
                with self.assertRaisesRegex(RuntimeError, '时长'):
                    pp.creative.verify_film(short, voiced=True)

    def test_redacted_failure_and_expiry(self):
        key = self.draft(RuntimeError('private details'))
        result = pp.draft_action('preview', key)
        self.assertEqual(result['status'], 'failed')
        self.assertNotIn('private', str(result))
        with patch.object(pp.time, 'monotonic', return_value=float('inf')):
            with self.assertRaises(ValueError):
                pp.draft_action('preview', key)
        self.assertNotIn(key['token'], pp._DRAFTS)

    def test_all_combinations_reuse_the_same_character(self):
        def proof(profile, scene, motion):
            return pp.proof(pp.program(self.art, profile, scene, motion))
        proofs = {proof(self.profile, s, m) for s in pp.SCENES for m in pp.MOTIONS}
        self.assertEqual(len(proofs), 1)
        other = proof(dict(self.profile, hair='waves', glasses='none'), 'plum', 'nod')
        self.assertNotIn(other, proofs)
        with patch.object(pp.creative, 'render') as render, tempfile.TemporaryDirectory() as folder:
            cfg = dict(scene='plum', motion='nod', portrait_sha256=pp.llm.sha256_text(other))
            frozen = dict(art=self.art, profile=self.profile, svg=other)
            with self.assertRaisesRegex(RuntimeError, '确认版本'):
                pp.run('', frozen, cfg, Path(folder), Mock())
            render.assert_not_called()

    def test_host_and_content_guards(self):
        class Handler(web.StudioHandler):
            def log_message(self, *args):
                pass
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                host = '127.0.0.1:' + str(server.server_port)
                for origin, body, expected in [('http://other', '{}', 403), ('http://'+host, '[]', 400),
                                                ('http://'+host, 'x'*4097, 413)]:
                    conn = HTTPConnection(host, timeout=5)
                    conn.request('POST', '/api/paper-portrait/confirm', body,
                                 headers={'Origin': origin, 'Content-Type': 'application/json', 'Connection': 'close'})
                    response = conn.getresponse()
                    response.read()
                    self.assertEqual(response.status, expected)
                    conn.close()
            finally:
                server.shutdown()
