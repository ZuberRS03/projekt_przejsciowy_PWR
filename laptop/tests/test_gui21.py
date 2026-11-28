"""Issue #21: testy modelu GUI bez wyswietlacza i bez fizycznych urzadzen."""
from __future__ import annotations

import csv
import io
from contextlib import redirect_stdout
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gui_backend import GuiBackend
from receiver import HEADER, IMU_META, IMU_SAMPLE, STATUS, SHOT
from test_clock_sync import report_for
from video_stream import FRAME_HEADER, VideoPump


def sync_packet(seq: int, stamps: tuple[int, int, int, int]) -> bytes:
    return HEADER.pack(0x5052, 1, 5, seq, stamps[3]) + struct.pack('<qqqq', *stamps)


class Gui21Tests(unittest.TestCase):
    def test_manual_marker_and_export_demo(self):
        with tempfile.TemporaryDirectory() as td:
            backend = GuiBackend(demo=True, sessions_dir=td)
            backend.start()
            backend.poll()
            frame = backend.latest_image()
            self.assertIsNotNone(frame)
            self.assertIsNotNone(backend.mark_frame(frame))
            self.assertEqual(len(backend.gallery), 1)
            self.assertEqual(backend.gallery[0].kind, 'GUI')
            path = backend.start_recording('marker test')
            # Demo timestamp belongs exclusively to demo, not ESP32 clock.
            backend.mark_frame(frame, note='manual')
            output = backend.stop_recording()
            self.assertEqual(path, output)
            with (path / 'markers.csv').open(newline='', encoding='utf-8') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['source'], 'GUI')
            self.assertEqual(int(rows[0]['frame_seq']), frame.frame.frame_seq)
            self.assertEqual(int(rows[0]['t_frame_center_ns']), frame.frame.t_center_ns())
            self.assertTrue(rows[0]['t_click_laptop_monotonic_ns'])
            zip_path = backend.export_last()
            with zipfile.ZipFile(zip_path) as z:
                self.assertIn(f'{path.name}/markers.csv', z.namelist())
                self.assertIn(f'{path.name}/summary.json', z.namelist())
            backend.close()

    def test_local_sync_reset_does_not_change_esp_epoch(self):
        backend = GuiBackend(demo=False)
        with redirect_stdout(io.StringIO()):
            for i in range(20):
                backend.udp.accept_packet(sync_packet(i, report_for(i)))
        self.assertTrue(backend.udp.sync.ready)
        epoch = backend.udp.session
        backend.reset_sync()
        self.assertFalse(backend.udp.sync.ready)
        self.assertEqual(epoch, backend.udp.session)
        self.assertEqual(len(backend.udp.sync.points), 0)
        backend.close()

    def test_terminal_telemetry_stream_is_opt_in(self):
        backend = GuiBackend(demo=False)
        imu_packet = (HEADER.pack(0x5052, 1, 1, 1, 1000000) +
                      IMU_META.pack(1, 0, 0) +
                      IMU_SAMPLE.pack(999999, 1, 2, 3, 4, 5, 6))
        status_packet = (HEADER.pack(0x5052, 1, 6, 2, 1001000) +
                         STATUS.pack(7400, -42, 1, 5))
        shot_packet = (HEADER.pack(0x5052, 1, 2, 3, 1002000) +
                       SHOT.pack(123, 1001999, 0))
        with redirect_stdout(io.StringIO()):
            backend.udp.accept_packet(imu_packet)
            self.assertFalse(backend.trace_lines)
            backend.trace_enabled = True
            backend.udp.accept_packet(status_packet)
            backend.udp.accept_packet(shot_packet)
            # Kolejny pakiet IMU po wlaczeniu terminala.
            backend.udp.accept_packet(HEADER.pack(0x5052, 1, 1, 4, 1003000) +
                                      IMU_META.pack(1, 0, 0) +
                                      IMU_SAMPLE.pack(1002999, 10, 20, 30, 40, 50, 60))
        output = [line for _, line in backend.trace_lines]
        self.assertTrue(any('[IMU' in line and 'acc=(10,20,30)' in line for line in output))
        self.assertTrue(any('[STATUS' in line and 'RSSI=-42' in line for line in output))
        self.assertTrue(any('[SHOT' in line and 'id=123' in line for line in output))
        self.assertTrue(any('[UDP' in line and 'seq=4' in line for line in output))
        self.assertTrue(any('SHOT #123' in line for line in output))
        backend.trace_enabled = False
        before = len(backend.trace_lines)
        backend._trace('EVENT', 'powinien byc pomiety')
        self.assertEqual(len(backend.trace_lines), before)
        backend.close()

    def test_terminal_category_filter(self):
        backend = GuiBackend(demo=True)
        backend.trace_enabled = True
        backend.trace_types = {'SHOT'}
        backend._trace('IMU', 'nie')
        backend._trace('SHOT', 'tak')
        self.assertEqual(len(backend.trace_lines), 1)
        self.assertIn('[SHOT', backend.trace_lines[0][1])
        backend.close()

    def test_video_preview_buffers_exact_frame_sequence(self):
        import zmq
        ctx = zmq.Context()
        push = ctx.socket(zmq.PUSH)
        port = push.bind_to_random_port('tcp://127.0.0.1')
        pump = VideoPump(f'tcp://127.0.0.1:{port}', preview_history_frames=2)
        pump.start()
        try:
            time.sleep(.15)
            for seq in range(3):
                width, height = 8, 4
                header = FRAME_HEADER.pack(0x5052, 1, 16, seq, 10_000_000_000+seq,
                                           seq, 10_000_000_000+seq*10_000_000,
                                           1000, 8333, 9209, width, height, 864, 1)
                push.send_multipart([header, bytes([10+seq])*(width*height)])
                self.assertEqual(pump.queue.get(timeout=2).frame_seq, seq)
            self.assertIsNone(pump.frame_image(0))
            self.assertEqual(pump.frame_image(1).pixels[0], 11)
            self.assertEqual(pump.latest_image().frame.frame_seq, 2)
        finally:
            pump.stop()
            push.close(0)
            ctx.term()


if __name__ == '__main__':
    unittest.main()
