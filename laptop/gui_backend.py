"""Issue #21: model GUI: odbior danych, zdarzenia, bezpieczne akcje lokalne.

Nie dotyka Tkintera. Wywoluj poll() w watku GUI. Sprzet nie potrzebuje
nowych komunikatow protokolu: reset synchronizacji dotyczy TYLKO laptopa.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import socket
import time
from typing import Callable

from correlation import Correlator, FrameInfo, MatchResult
from integrated_receiver import IntegratedUdpReceiver, MatchLogger
from receiver import HEADER, IMU_META, IMU_SAMPLE, SHOT, STATUS, SYNC_REPORT
from session_logger import SessionLogger
from video_stream import FramePixels, VideoPump
from export_session import export_session


@dataclass(frozen=True)
class GalleryEvent:
    kind: str  # SHOT / GUI
    title: str
    info: str
    frame: FrameInfo | None
    picture: FramePixels | None


class GuiUdpReceiver(IntegratedUdpReceiver):
    def __init__(self, correlation: Correlator, on_shot: Callable[[int, int], None],
                 trace: Callable[[str, str], None],
                 tracing: Callable[[str], bool]):
        super().__init__(correlation, csv_path=None, session_logger=None)
        self.on_shot = on_shot
        self.trace = trace
        self.tracing = tracing

    def accept_packet(self, packet: bytes) -> None:
        if self.tracing('UDP') and len(packet) >= HEADER.size:
            _magic, _version, kind, seq, t_send = HEADER.unpack_from(packet)
            self.trace('UDP', f'pkt seq={seq} typ={kind} t_send_ESP={t_send} us bajty={len(packet)}')
        super().accept_packet(packet)

    def _handle_imu(self, payload: bytes) -> None:
        super()._handle_imu(payload)
        if not self.tracing('IMU'):
            return
        count, _sensor_range, _reserved = IMU_META.unpack_from(payload)
        for idx in range(count):
            t_us, ax, ay, az, gx, gy, gz = IMU_SAMPLE.unpack_from(
                payload, IMU_META.size + idx * IMU_SAMPLE.size)
            self.trace('IMU', f't_ESP={t_us} us '
                       f'acc=({ax},{ay},{az}) gyro=({gx},{gy},{gz}) [raw int16]')

    def _handle_shot(self, payload: bytes) -> None:
        previous = self.unique_shots
        super()._handle_shot(payload)
        shot_id, shot_t_us, repeat = SHOT.unpack(payload)
        if self.tracing('SHOT'):
            self.trace('SHOT', f'id={shot_id} t_ESP={shot_t_us} us '
                       f'repeat={repeat} {"NOWY" if self.unique_shots != previous else "DUPLIKAT"}')
        if self.unique_shots != previous:
            self.on_shot(shot_id, shot_t_us)

    def _handle_status(self, payload: bytes) -> None:
        super()._handle_status(payload)
        if self.tracing('STATUS'):
            battery, rssi, flags, overruns = STATUS.unpack(payload)
            self.trace('STATUS', f'bateria_raw={battery} RSSI={rssi} dBm '
                       f'WiFi={bool(flags & 1)} IMU_overruns={overruns}')

    def _handle_sync(self, payload: bytes) -> None:
        super()._handle_sync(payload)
        if self.tracing('SYNC'):
            t1, t2, t3, t4 = SYNC_REPORT.unpack(payload)
            row = self.last_sync_row or {}
            self.trace('SYNC', f't1_ESP={t1} t2_RPi={t2} t3_RPi={t3} t4_ESP={t4} '
                       f'RTT={row.get("rtt_us", "?")} us '
                       f'filtered={row.get("selected", "?")} '
                       f'READY={row.get("ready", "?")} '
                       f'drift={row.get("drift_ppm", "?")} ppm')


class GuiBackend:
    def __init__(self, host: str = '0.0.0.0', port: int = 5000,
                 video_endpoint: str = 'tcp://192.168.50.10:5555',
                 sessions_dir: str = 'laptop/sessions', calibration_ns: int = 0,
                 demo: bool = False):
        self.host, self.port, self.video_endpoint = host, port, video_endpoint
        self.sessions_dir = Path(sessions_dir)
        self.calibration_ns = calibration_ns
        self.demo = demo
        self.messages: deque[str] = deque(maxlen=400)
        # Terminal jest opcjonalny. Nie tworzymy tekstowych kopii surowych
        # strumieni przy zamknietym oknie i nie dotykamy sciezki zapisu #23.
        self.trace_enabled = False
        self.trace_types = {'UDP', 'IMU', 'SHOT', 'SYNC', 'STATUS', 'VIDEO', 'MATCH', 'EVENT'}
        self.trace_lines: deque[tuple[str, str]] = deque(maxlen=6000)
        self.trace_dropped = 0
        self.gallery: deque[GalleryEvent] = deque(maxlen=20)
        self.recorder: SessionLogger | None = None
        self.last_saved_session: Path | None = None
        self.last_frame: FrameInfo | None = None
        self._marker_id = 0
        self._socket: socket.socket | None = None
        self.video: VideoPump | None = None
        self._last_frame_arrival = 0.0
        self._demo_image: FramePixels | None = None
        self._demo_seq = 0
        self._demo_next_time = 0.0
        self._closed = False
        self._session_start_counters: dict[str, int] = {}
        self._video_count_at_last_second = 0
        self._last_fps_time = time.monotonic()
        self.camera_fps = 0.0
        self.correlator = Correlator(calibration_ns=calibration_ns,
                                     on_result=self._on_match)
        self.match_logger = MatchLogger(None, session_logger=None)
        self.udp = GuiUdpReceiver(self.correlator, self._on_shot, self._trace, self.is_tracing)

    def is_tracing(self, category: str) -> bool:
        return self.trace_enabled and category in self.trace_types

    def _trace(self, category: str, line: str) -> None:
        if not self.is_tracing(category):
            return
        if len(self.trace_lines) == self.trace_lines.maxlen:
            self.trace_dropped += 1
        stamp = datetime.now().strftime('%H:%M:%S.%f')[:-3]
        self.trace_lines.append((category, f'[{stamp}] [{category:6s}] {line}'))

    def _log(self, line: str) -> None:
        stamp = datetime.now().strftime('%H:%M:%S')
        self.messages.append(f'[{stamp}] {line}')
        self._trace('EVENT', line)

    def start(self) -> None:
        if self.demo:
            self._log('DEMO: sztuczny obraz; brak polaczenia z urzadzeniami')
            return
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self._socket.bind((self.host, self.port))
            self._socket.setblocking(False)
            self.video = VideoPump(self.video_endpoint, preview_history_frames=160)
            self.video.start()
        except Exception:
            self._socket.close()
            self._socket = None
            raise
        self._log(f'Nasluch ESP32 UDP {self.host}:{self.port}')
        self._log(f'Kamera ZeroMQ {self.video_endpoint}')

    def _on_shot(self, shot_id: int, timestamp_us: int) -> None:
        self._log(f'SHOT #{shot_id} • t_ESP={timestamp_us} µs')

    def _on_match(self, result: MatchResult) -> None:
        self.match_logger(result)
        if self.is_tracing('MATCH'):
            self._trace('MATCH', f'shot={result.shot.shot_id} status={result.status} '+
                        f'frame={result.frame.frame_seq if result.frame else "—"} '+
                        f'delta={result.delta_ns/1e6:+.3f} ms' if result.delta_ns is not None
                        else f'shot={result.shot.shot_id} status={result.status} (brak delta)')
        picture = self.video.frame_image(result.frame.frame_seq, result.frame.t_sensor_ns) if self.video and result.frame else None
        delta = (f'{result.delta_ns/1e6:+.3f} ms'
                 if result.delta_ns is not None else 'brak')
        self.gallery.appendleft(GalleryEvent(
            kind='SHOT', title=f'Strzal #{result.shot.shot_id}',
            info=f'{result.status} • delta={delta}',
            frame=result.frame, picture=picture))
        self._log(f'MATCH #{result.shot.shot_id}: {result.status}, delta={delta}'
                  + ('' if picture or result.frame is None else ' (piksele poza historia)'))

    def latest_image(self) -> FramePixels | None:
        return self._demo_image if self.demo else self.video.latest_image() if self.video else None

    def _poll_demo(self) -> None:
        now = time.monotonic()
        if now < self._demo_next_time:
            return
        self._demo_next_time = now + 1/30
        self._demo_seq += 1
        w, h = 320, 180
        x = (self._demo_seq * 3) % w
        y = int(h/2 + 38 * __import__('math').sin(self._demo_seq / 14))
        # Single-channel Y8 synthetic target preview, no hardware illusion.
        canvas = bytearray([35] * (w * h))
        for yy in range(max(0, y-2), min(h, y+3)):
            for xx in range(max(0, x-2), min(w, x+3)):
                canvas[yy*w+xx] = 235
        for yy in range(h):
            canvas[yy*w + w//2] = 80
        for xx in range(w):
            canvas[(h//2)*w + xx] = 80
        ts = time.monotonic_ns()
        frame = FrameInfo(self._demo_seq, self._demo_seq, ts, 1000,
                          33333, 100, w, h, h)
        self._demo_image = FramePixels(frame, bytes(canvas))
        self.last_frame = frame
        self._last_frame_arrival = now
        self.correlator.add_frame(frame)
        if self.recorder:
            self.recorder.record_frame(frame, self.calibration_ns)
        self.camera_fps = 30.0
        self._trace('VIDEO', f'frame={frame.frame_seq} t_sensor_RPi={frame.t_sensor_ns} ns exp={frame.exposure_us} us rozmiar={w}x{h} (DEMO)')

    def poll(self) -> None:
        if self.demo:
            self._poll_demo()
            return
        sock = self._socket
        if sock is not None:
            for _ in range(128):
                try:
                    packet, _ = sock.recvfrom(2048)
                except BlockingIOError:
                    break
                except OSError as exc:
                    self._log(f'UDP error: {exc}')
                    break
                try:
                    self.udp.accept_packet(packet)
                except ValueError as exc:
                    self.udp.invalid += 1
                    self._log(f'INVALID UDP: {exc}')
        if self.video:
            for _ in range(256):
                try:
                    frame = self.video.queue.get_nowait()
                except __import__('queue').Empty:
                    break
                if self.correlator.add_frame(frame):
                    if self.is_tracing('VIDEO'):
                        self._trace('VIDEO', f'frame={frame.frame_seq} seq={frame.seq} '
                                    f't_sensor_RPi={frame.t_sensor_ns} ns '
                                    f'exp={frame.exposure_us} us duration={frame.frame_duration_us} us '
                                    f'rozmiar={frame.width}x{frame.height}')
                    self.last_frame = frame
                    self._last_frame_arrival = time.monotonic()
                    if self.recorder:
                        self.recorder.record_frame(frame, self.calibration_ns)
            now = time.monotonic()
            if now - self._last_fps_time >= 1:
                count = self.correlator.total_frames
                self.camera_fps = ((count - self._video_count_at_last_second)
                                   / (now - self._last_fps_time))
                self._video_count_at_last_second = count
                self._last_fps_time = now
        self.correlator.expire()

    def mark_frame(self, displayed: FramePixels | None, note: str = '') -> GalleryEvent | None:
        """Simulated marker: saved in markers.csv, never sent as ESP SHOT.

        The chosen frame comes from what the user has seen on screen.
        Laptop click monotonic time is NOT translated to RPi clock.
        """
        if displayed is None or (not self.demo and time.monotonic() - self._last_frame_arrival > 2.0):
            self._log('GUI_MARK: brak aktualnej klatki z kamery')
            return None
        self._marker_id += 1
        frame = displayed.frame
        event = GalleryEvent('GUI', f'Test #{self._marker_id}',
                             f'Klatka {frame.frame_seq} • bez spustu', frame, displayed)
        self.gallery.appendleft(event)
        if self.recorder:
            self.recorder.record('markers', {
                'marker_id': self._marker_id, 'source': 'GUI',
                'esp_epoch': self.udp.session, 'frame_seq': frame.frame_seq,
                't_sensor_ns': frame.t_sensor_ns,
                't_frame_center_ns': frame.t_center_ns(self.calibration_ns),
                't_click_laptop_monotonic_ns': time.monotonic_ns(),
                'click_utc': datetime.now(timezone.utc).isoformat(),
                'note': note,
            })
        self._log(f'GUI_MARK #{self._marker_id}: frame={frame.frame_seq} '
                  f't_RPi={frame.t_center_ns(self.calibration_ns)} ns'
                  + (' [ZAPIS]' if self.recorder else ' [bez zapisu]'))
        return event

    def reset_sync(self) -> None:
        """Reset laptop clock model ONLY. ESP32/RPi continue uninterrupted."""
        if self.demo:
            self._log('DEMO: reset synchronizacji pominięty')
            return
        self.udp.sync.reset()
        self.udp.last_sync_row = None
        self.correlator.reset_esp_session()
        if self.recorder:
            self.recorder.event('GUI_SYNC_RESET', self.udp.session,
                                'Lokalny reset modelu laptopa; bez restartu urzadzen')
        self._log('SYNC RESET: lokalny model wyczyszczony; oczekiwanie na nowe raporty')

    def diagnostics(self) -> dict[str, str]:
        now = time.monotonic()
        if self.demo:
            return {'esp': 'DEMO', 'rpi': 'DEMO', 'sync': 'DEMO',
                    'imu': '—', 'fps': '30.0', 'rssi': '—', 'overruns': '—',
                    'frames': str(self.correlator.total_frames),
                    'shots': str(self.udp.unique_shots)}
        imu_arrival = self.udp.last_imu_arrived_at or 0.0
        rpi_up = now - self._last_frame_arrival < 2.0
        esp_up = now - imu_arrival < 2.0
        fit = self.udp.sync.fit
        stat = getattr(self.udp, 'last_status', None)
        last_imu = self.udp.last_imu
        return {
            'esp': 'ONLINE' if esp_up else 'BRAK DANYCH',
            'rpi': 'ONLINE' if rpi_up else 'BRAK WIDEO',
            'sync': 'READY' if esp_up and fit else 'WAITING',
            'imu': (f'acc={last_imu[1:4]}, gyro={last_imu[4:7]}'
                    if esp_up and last_imu else '—'),
            'fps': f'{self.camera_fps:.1f}',
            'rssi': f'{stat[0]} dBm' if stat and esp_up else '—',
            'overruns': str(stat[2]) if stat and esp_up else '—',
            'frames': str(self.correlator.total_frames),
            'shots': str(self.udp.unique_shots),
            'drift': f'{fit.drift_ppm:+.2f} ppm' if fit else '—',
            'rtt': f'{fit.min_rtt_us/1000:.2f} ms' if fit else '—',
        }

    def start_recording(self, name: str = '') -> Path:
        if self.recorder:
            raise RuntimeError('Sesja jest juz rejestrowana')
        logger = SessionLogger(self.sessions_dir, name=name,
                               config={'origin': 'GUI #21', 'video_endpoint': self.video_endpoint,
                                       'calibration_ns': self.calibration_ns,
                                       'frame_images': 'RAM preview only; not archived',
                                       'manual_markers': 'markers.csv; no ESP SHOT injection',
                                       'demo_mode': self.demo})
        self._session_start_counters = {
            'shots': self.udp.unique_shots,
            'matches': self.correlator.matched,
            'frames': self.correlator.total_frames,
            'frame_loss': self.correlator.missing_frames,
            'udp_loss': self.udp.missing_seq,
            'video_queue_drops': self.video.queue_drops if self.video else 0,
        }
        self.recorder = logger
        self.udp.session_logger = logger
        self.match_logger.session_logger = logger
        logger.event('GUI_SESSION_START', self.udp.session, name)
        self._log(f'START SESJI: {logger.path}')
        return logger.path

    def stop_recording(self) -> Path:
        if self.recorder is None:
            raise RuntimeError('Nie ma aktywnej sesji')
        logger = self.recorder
        self.correlator.finish()  # zapisz END_WITHOUT_FRAME dla wiszacych SHOT
        self.udp.session_logger = None
        self.match_logger.session_logger = None
        self.recorder = None
        logger.event('GUI_SESSION_STOP', self.udp.session)
        result = logger.close({
            'esp_epochs': self.udp.session,
            'shots_unique': self.udp.unique_shots - self._session_start_counters['shots'],
            'matches': self.correlator.matched - self._session_start_counters['matches'],
            'video_frames': self.correlator.total_frames - self._session_start_counters['frames'],
            'video_missing_frame_seq': (self.correlator.missing_frames
                                        - self._session_start_counters['frame_loss']),
            'udp_missing_seq': self.udp.missing_seq - self._session_start_counters['udp_loss'],
            'video_queue_drops': ((self.video.queue_drops if self.video else 0)
                                  - self._session_start_counters['video_queue_drops']),
        })
        self.last_saved_session = result
        self._log(f'STOP SESJI: {result} • dropped={logger.dropped}, error={logger.error}')
        return result

    def export_last(self) -> Path:
        if self.recorder is not None:
            raise RuntimeError('Najpierw zakoncz sesje')
        if not self.last_saved_session:
            raise RuntimeError('Brak zakonczonej sesji w tym uruchomieniu')
        path = export_session(self.last_saved_session)
        self._log(f'EKSPORT ZIP: {path}')
        return path

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.video:
            self.video.stop()
        if self._socket:
            self._socket.close()
        self.correlator.finish()
        if self.recorder:
            self.stop_recording()
        self.udp.close()
        self.match_logger.close()
