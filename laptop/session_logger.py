"""Issue #23: zapis pomiarow do osobnej sesji (bez blokowania odbioru).

Dane liczbowe i metadane klatek trafiaja do CSV. Obrazy Y8 nie sa tutaj
archiwizowane. Czasy RPi pochodza tylko z modelu #14 lub z metadanych
kamery; monotoniczny czas laptopa nie sluzy do synchronizacji.
"""
from __future__ import annotations

from datetime import datetime, timezone
import csv
import json
from pathlib import Path
import queue
import threading
import time
from typing import Any, Mapping


SCHEMAS = {
    'imu': (
        'esp_epoch', 't_esp_us', 't_rpi_ns', 'ax', 'ay', 'az',
        'gx', 'gy', 'gz', 'sensor_range', 'sync_ready',
    ),
    'shots': (
        'esp_epoch', 'shot_id', 't_esp_us', 't_rpi_ns',
        'repeat', 'sync_ready',
    ),
    'frames': (
        'seq', 'frame_seq', 't_sensor_ns', 't_center_ns',
        'exposure_us', 'frame_duration_us', 'line_time_ns',
        'width', 'height', 'sensor_rows',
    ),
    'sync': (
        'session', 't1_us', 't2_ns', 't3_ns', 't4_us', 'esp_mid_us',
        'rpi_mid_us', 'rtt_us', 'selected', 'ready', 'n_selected',
        'n_window', 'a', 'b_us', 'drift_ppm', 'rms_residual_us',
    ),
    'matches': (
        'session', 'shot_id', 'status', 't_shot_esp_us', 't_shot_rpi_ns',
        'frame_seq', 't_frame_center_ns', 'delta_frame_minus_shot_ns',
        'abs_delta_ms', 'imu_t_esp_us', 'imu_t_rpi_ns', 'imu_delta_ms',
        'sync_filtered', 'sync_min_rtt_ms', 'sync_drift_ppm',
        'sync_rms_residual_us',
    ),
    'status': (
        'esp_epoch', 't_send_esp_us', 'battery_raw', 'rssi_dbm',
        'wifi_connected', 'imu_overruns',
    ),
    'events': ('event', 'esp_epoch', 'local_monotonic_ns', 'details'),
    'markers': (
        'marker_id', 'source', 'esp_epoch', 'frame_seq', 't_sensor_ns',
        't_frame_center_ns', 't_click_laptop_monotonic_ns', 'click_utc',
        'note',
    ),
}


class SessionLogger:
    """Przetwarzanie zdarzen w kolejce RAM, zapis CSV na osobnym watku.

    record() nie wykonuje operacji dyskowych i nie blokuje watku odbioru.
    Gdy dysk nie nadaza, incrementujemy dropped (nie ukrywamy utraty).
    """

    def __init__(self, base_dir: str | Path, *, config: Mapping[str, Any] | None = None,
                 name: str = '', max_queue: int = 32768) -> None:
        if max_queue < 1:
            raise ValueError('max_queue musi byc >= 1')
        self.started_utc = datetime.now(timezone.utc)
        self.started_monotonic = time.monotonic()
        base = Path(base_dir)
        base.mkdir(parents=True, exist_ok=True)
        stem = self.started_utc.astimezone().strftime('%Y-%m-%d_%H-%M-%S')
        # Unikalne katalogi, nawet dla dwoch startow w jednej sekundzie.
        for suffix in range(1000):
            target = base / (stem if suffix == 0 else f'{stem}_{suffix:03d}')
            try:
                target.mkdir(exist_ok=False)
                self.path = target
                break
            except FileExistsError:
                continue
        else:
            raise RuntimeError('Nie mozna utworzyc unikalnego katalogu sesji')

        self.queue: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue(maxsize=max_queue)
        self.stopping = threading.Event()
        self.dropped = 0
        self.enqueued = 0
        self.written: dict[str, int] = {kind: 0 for kind in SCHEMAS}
        self.error: str | None = None
        self._closed = False
        self._metadata = {
            'format_version': 1,
            'started_utc': self.started_utc.isoformat(),
            'name': name,
            'config': dict(config or {}),
            'timestamp_notes': {
                't_esp_us': 'czas monotoniczny ESP32 w danej epoce',
                't_rpi_ns': 'czas CLOCK_MONOTONIC RPi; puste gdy SYNC niegotowy',
                't_sensor_ns': 'SensorTimestamp klatki w domenie RPi',
                'local_monotonic_ns': 'czas laptopa; NIE porownywac z czasem RPi',
                't_center_ns': 'model srodka obrazu, C wedlug parametru programu',
                't_click_laptop_monotonic_ns': 'lokalny czas GUI; nie jest zegarem RPi',
            },
        }
        (self.path / 'metadata.json').write_text(
            json.dumps(self._metadata, indent=2, ensure_ascii=False) + '\n',
            encoding='utf-8',
        )
        self.worker = threading.Thread(target=self._write_loop,
                                       name='Session-CSV-writer', daemon=True)
        self.worker.start()

    def record(self, kind: str, values: Mapping[str, Any]) -> bool:
        if kind not in SCHEMAS:
            raise ValueError(f'Nieznany strumien sesji: {kind}')
        if self._closed or self.stopping.is_set() or self.error is not None:
            return False
        row = {field: ('' if values.get(field) is None else values[field])
               for field in SCHEMAS[kind]}
        try:
            self.queue.put_nowait((kind, row))
        except queue.Full:
            self.dropped += 1
            return False
        self.enqueued += 1
        return True

    def record_frame(self, frame: Any, calibration_ns: int = 0) -> bool:
        """Zapisuj tylko metadane klatki juz zaakceptowanej przez Correlator."""
        return self.record('frames', {
            'seq': frame.seq, 'frame_seq': frame.frame_seq,
            't_sensor_ns': frame.t_sensor_ns,
            't_center_ns': frame.t_center_ns(calibration_ns),
            'exposure_us': frame.exposure_us,
            'frame_duration_us': frame.frame_duration_us,
            'line_time_ns': frame.line_time_ns,
            'width': frame.width, 'height': frame.height,
            'sensor_rows': frame.sensor_rows,
        })

    def event(self, event: str, epoch: int, details: str = '') -> bool:
        return self.record('events', {
            'event': event,
            'esp_epoch': epoch,
            'local_monotonic_ns': time.monotonic_ns(),
            'details': details,
        })

    def _write_loop(self) -> None:
        handles = {}
        try:
            writers = {}
            for kind, fields in SCHEMAS.items():
                f = (self.path / f'{kind}.csv').open('x', encoding='utf-8', newline='')
                handles[kind] = f
                writers[kind] = csv.DictWriter(f, fieldnames=fields)
                writers[kind].writeheader()
            last_flush = time.monotonic()
            while not self.stopping.is_set() or not self.queue.empty():
                try:
                    kind, values = self.queue.get(timeout=0.1)
                except queue.Empty:
                    kind = None
                if kind is not None:
                    writers[kind].writerow(values)
                    self.written[kind] += 1
                    self.queue.task_done()
                if time.monotonic() - last_flush >= 1.0:
                    for f in handles.values():
                        f.flush()
                    last_flush = time.monotonic()
        except Exception as exc:
            self.error = f'{type(exc).__name__}: {exc}'
        finally:
            for f in handles.values():
                try:
                    f.close()
                except OSError:
                    pass

    def close(self, summary: Mapping[str, Any] | None = None) -> Path:
        if self._closed:
            return self.path
        self._closed = True
        self.stopping.set()
        self.worker.join()  # nie pozostawiamy niedopisanych danych przy Ctrl+C
        result = {
            'started_utc': self.started_utc.isoformat(),
            'ended_utc': datetime.now(timezone.utc).isoformat(),
            'duration_s': round(time.monotonic() - self.started_monotonic, 3),
            'queued_rows': self.enqueued,
            'written_rows': self.written,
            'dropped_rows': self.dropped,
            'writer_error': self.error,
            'system': dict(summary or {}),
        }
        (self.path / 'summary.json').write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + '\n',
            encoding='utf-8',
        )
        return self.path
