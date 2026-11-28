"""Issue #23: testy zapisu sesji bez ESP32, RPi i kamery."""
import csv
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from correlation import Correlator, FrameInfo
from export_session import export_session
from integrated_receiver import IntegratedUdpReceiver, MatchLogger
from receiver import HEADER, IMU_META, IMU_SAMPLE, SHOT, STATUS
from session_logger import SessionLogger
from test_clock_sync import report_for


def packet(seq, kind, t_send, payload):
    return HEADER.pack(0x5052, 1, kind, seq, t_send) + payload


def csv_rows(root: Path, name: str) -> list[dict]:
    with (root / f'{name}.csv').open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


class Session23Tests(unittest.TestCase):
    def test_complete_recording_raw_unsynced_synced_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = SessionLogger(tmp, name='test #23', config={'video_mode': 'metadata only'})
            results = MatchLogger(None, session_logger=log)
            c = Correlator(on_result=results)
            r = IntegratedUdpReceiver(c, session_logger=log)
            with redirect_stdout(io.StringIO()):
                # Zapis nie zalezy od READY.
                r.accept_packet(packet(0, 1, 4_000_100,
                    IMU_META.pack(1, 0, 0) + IMU_SAMPLE.pack(4_000_000, 1, 2, 3, 4, 5, 6)))
                r.accept_packet(packet(1, 2, 4_100_100, SHOT.pack(1, 4_100_000, 0)))
                for i in range(20):
                    ts = report_for(i)
                    r.accept_packet(packet(i + 2, 5, ts[3], struct.pack('<qqqq', *ts)))
                self.assertTrue(r.sync.ready)
                r.accept_packet(packet(22, 6, 24_030_000, STATUS.pack(3300, -42, 1, 77)))
                r.accept_packet(packet(23, 1, 24_050_000,
                    IMU_META.pack(2, 3, 0) +
                    IMU_SAMPLE.pack(24_048_000, 10, 11, 12, 13, 14, 15) +
                    IMU_SAMPLE.pack(24_049_000, 20, 21, 22, 23, 24, 25)))
                t_shot = 24_050_000
                r.accept_packet(packet(24, 2, 24_052_000, SHOT.pack(2, t_shot, 0)))
                r.accept_packet(packet(25, 2, 24_052_500, SHOT.pack(2, t_shot, 1)))
                shot_rpi_ns = r.sync.to_rpi_ns(t_shot)
                for j in range(7):
                    sensor_ns = shot_rpi_ns - 23_000_000 + j * 8_333_000
                    frame = FrameInfo(j, j, sensor_ns, 1000, 8333, 9209, 640, 360, 864)
                    if c.add_frame(frame):
                        log.record_frame(frame)
                self.assertEqual(c.matched, 1)
                r.accept_packet(packet(0, 6, 100_000, STATUS.pack(3300, -40, 1, 0)))
                self.assertEqual(r.session, 2)
                self.assertFalse(r.sync.ready)
            c.finish()
            r.close()
            results.close()
            path = log.close({'test': 'synthetic'})
            metadata = json.loads((path / 'metadata.json').read_text(encoding='utf-8'))
            summary = json.loads((path / 'summary.json').read_text(encoding='utf-8'))
            self.assertEqual(metadata['name'], 'test #23')
            self.assertEqual(summary['dropped_rows'], 0)
            self.assertIsNone(summary['writer_error'])
            self.assertEqual(len(csv_rows(path, 'imu')), 3)
            self.assertEqual(csv_rows(path, 'imu')[0]['t_rpi_ns'], '')
            self.assertEqual(csv_rows(path, 'imu')[1]['sensor_range'], '3')
            self.assertNotEqual(csv_rows(path, 'imu')[1]['t_rpi_ns'], '')
            self.assertEqual(len(csv_rows(path, 'shots')), 2)  # bez duplikatu
            self.assertEqual(csv_rows(path, 'shots')[0]['sync_ready'], '0')
            self.assertEqual(len(csv_rows(path, 'sync')), 20)
            self.assertEqual(csv_rows(path, 'sync')[-1]['ready'], '1')
            self.assertEqual(len(csv_rows(path, 'frames')), 7)
            self.assertEqual([x['status'] for x in csv_rows(path, 'matches')],
                             ['UNSYNCED', 'MATCH'])
            self.assertEqual([x['esp_epoch'] for x in csv_rows(path, 'status')], ['1', '2'])
            self.assertEqual(csv_rows(path, 'events')[0]['event'], 'ESP_RESTART')

    def test_unique_sessions_export_and_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = SessionLogger(tmp)
            first.record('events', {'event': 'START', 'esp_epoch': 1,
                                    'local_monotonic_ns': 123, 'details': 'ok'})
            p1 = first.close()
            second = SessionLogger(tmp)
            p2 = second.close()
            self.assertNotEqual(p1, p2)
            self.assertFalse(first.record('events', {}))
            dest = export_session(p1)
            with zipfile.ZipFile(dest) as z:
                self.assertIn(f'{p1.name}/metadata.json', z.namelist())
                self.assertIn(f'{p1.name}/events.csv', z.namelist())
                self.assertIn(f'{p1.name}/summary.json', z.namelist())
            with self.assertRaises(ValueError):
                export_session(Path(tmp))
            with self.assertRaises(ValueError):
                export_session(p1, p1 / 'bad.zip')


if __name__ == '__main__':
    unittest.main()
