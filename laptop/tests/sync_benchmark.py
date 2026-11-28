#!/usr/bin/env python3
"""Offline benchmark synchronizacji ESP32 <-> Raspberry Pi (issue #22).

Wejscie: CSV z `python laptop/receiver.py --csv laptop/logs/sync.csv`.
Nie wymaga zmiany firmware ani protokolu. Python >= 3.10.
Wykresy (opcjonalnie): `python -m pip install matplotlib`.

UWAGA: reszty i bledy predykcji miedzy punktami SYNC nie sa niezaleznym
pomiarem bezwzglednej dokladnosci synchronizacji. Obejmują asymetrie
opoznien i jitter sieciowy.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import json
from math import ceil, floor, isfinite, sqrt
from pathlib import Path
from statistics import fmean, median, pstdev
import sys

REQUIRED = {
    "session", "t1_us", "t2_ns", "t3_ns", "t4_us",
    "selected", "ready", "a", "b_us", "drift_ppm", "rms_residual_us",
}
MAX_MODEL_AGE_S = 3.0  # Nie oceniaj predykcji z przestarzalego modelu.


@dataclass(frozen=True)
class Record:
    session: int
    t1_us: int
    t2_ns: int
    t3_ns: int
    t4_us: int
    esp_mid_us: float
    rpi_mid_us: float
    rtt_us: float
    selected: bool
    ready: bool
    a: float | None
    b_us: float | None
    drift_ppm: float | None
    rms_residual_us: float | None


@dataclass(frozen=True)
class Prediction:
    elapsed_s: float
    rtt_us: float
    error_us: float       # prognoza t_RPi minus punkt SYNC w domenie RPi
    selected: bool        # wybrany wg filtra RTT w CHWILI rejestracji punktu


def optional_float(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    number = float(value)
    if not isfinite(number):
        raise ValueError("Niepoprawna liczba (NaN/Inf)")
    return number


def parse_record(raw: dict[str, str]) -> Record:
    t1 = int(raw["t1_us"])
    t2 = int(raw["t2_ns"])
    t3 = int(raw["t3_ns"])
    t4 = int(raw["t4_us"])
    if t1 < 0 or t2 < 0 or t3 < t2 or t4 < t1:
        raise ValueError("Niepoprawna kolejnosc timestampow")
    # Odejmowanie na liczbach calkowitych PRZED konwersja na float;
    # analogicznie jak w laptop/clock_sync.py.
    server_us = (t3 - t2) / 1000.0
    rtt_us = (t4 - t1) - server_us
    if rtt_us < 0:
        raise ValueError("Ujemne RTT")
    esp_mid_us = t1 + (t4 - t1) / 2.0
    rpi_mid_us = t2 / 1000.0 + (t3 - t2) / 2000.0
    return Record(
        session=int(raw["session"]),
        t1_us=t1,
        t2_ns=t2,
        t3_ns=t3,
        t4_us=t4,
        esp_mid_us=esp_mid_us,
        rpi_mid_us=rpi_mid_us,
        rtt_us=rtt_us,
        selected=bool(int(raw["selected"])),
        ready=bool(int(raw["ready"])),
        a=optional_float(raw["a"]),
        b_us=optional_float(raw["b_us"]),
        drift_ppm=optional_float(raw["drift_ppm"]),
        rms_residual_us=optional_float(raw["rms_residual_us"]),
    )


def read_sessions(csv_path: Path) -> tuple[dict[int, list[Record]], int]:
    groups: dict[int, list[Record]] = {}
    rejected = 0
    with csv_path.open("r", newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError("CSV nie zawiera wymaganych kolumn: " + ", ".join(sorted(missing)))
        for line_num, raw in enumerate(reader, 2):
            try:
                rec = parse_record(raw)
            except (ValueError, KeyError, TypeError) as exc:
                rejected += 1
                print(f"[WARN] Pomijam wiersz {line_num}: {exc}", file=sys.stderr)
                continue
            current = groups.setdefault(rec.session, [])
            if current and rec.esp_mid_us <= current[-1].esp_mid_us:
                rejected += 1
                print(f"[WARN] Wiersz {line_num}: niechronologiczny punkt sesji {rec.session}",
                      file=sys.stderr)
                continue
            current.append(rec)
    return groups, rejected


def percentile(values: list[float], percentage: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentage / 100.0
    low, high = floor(position), ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def describe(values: list[float]) -> dict[str, float | int | None]:
    return {
        "n": len(values),
        "mean": fmean(values) if values else None,
        "median": median(values) if values else None,
        "std": pstdev(values) if len(values) >= 2 else None,
        "p95": percentile(values, 95),
        "max": max(values) if values else None,
        "min": min(values) if values else None,
    }


def predict_next(records: list[Record]) -> list[Prediction]:
    """Walk-forward: uzywamy wylacznie modelu z POPRZEDNIEGO raportu.

    To zapobiega ocenianiu punktu przez model, do ktorego sam trafil.
    Brak obserwacji przeplywu miedzy raportami: po przerwie >3 s
    prognozy pomijamy jako potencjalnie oparte na wygaslym modelu.
    """
    predictions: list[Prediction] = []
    if not records:
        return predictions
    start = records[0].esp_mid_us
    for previous, current in zip(records, records[1:]):
        age_s = (current.esp_mid_us - previous.esp_mid_us) / 1e6
        if age_s > MAX_MODEL_AGE_S or not previous.ready:
            continue
        if previous.a is None or previous.b_us is None:
            continue
        predicted_rpi_us = previous.a * current.esp_mid_us + previous.b_us
        predictions.append(Prediction(
            elapsed_s=(current.esp_mid_us - start) / 1e6,
            rtt_us=current.rtt_us,
            error_us=predicted_rpi_us - current.rpi_mid_us,
            selected=current.selected,
        ))
    return predictions


def session_result(session: int, records: list[Record]) -> tuple[dict, list[Prediction]]:
    start = records[0].esp_mid_us
    gaps_s = [
        (b.esp_mid_us - a.esp_mid_us) / 1e6
        for a, b in zip(records, records[1:])
    ]
    predictions = predict_next(records)
    errors = [p.error_us for p in predictions]
    selected_errors = [p.error_us for p in predictions if p.selected]
    drifts = [p.drift_ppm for p in records if p.ready and p.drift_ppm is not None]
    residuals = [p.rms_residual_us for p in records
                 if p.ready and p.rms_residual_us is not None]
    result = {
        "session": session,
        "reports": len(records),
        "duration_s": round((records[-1].esp_mid_us - start) / 1e6, 3),
        "ready_reports": sum(p.ready for p in records),
        "gaps_over_2s": sum(gap > 2.0 for gap in gaps_s),
        "max_gap_s": max(gaps_s, default=0.0),
        "rtt_ms": describe([r.rtt_us / 1000 for r in records]),
        "drift_ppm": describe(drifts),
        "logged_rms_residual_us": describe(residuals),
        "next_report_error_us": describe(errors),
        "next_report_abs_error_us": describe([abs(e) for e in errors]),
        "selected_next_report_abs_error_us": describe([abs(e) for e in selected_errors]),
        "evaluated_reports": len(predictions),
        "selected_evaluated_reports": len(selected_errors),
    }
    return result, predictions


def save_predictions(path: Path, predictions: list[Prediction]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["elapsed_s", "rtt_ms", "error_us", "abs_error_us", "selected"])
        for p in predictions:
            writer.writerow([
                f"{p.elapsed_s:.6f}", f"{p.rtt_us / 1000:.6f}",
                f"{p.error_us:.6f}", f"{abs(p.error_us):.6f}", int(p.selected),
            ])


def fmt(value: object, decimals: int = 3) -> str:
    if value is None:
        return "n/d"
    if isinstance(value, (float, int)):
        return f"{value:.{decimals}f}"
    return str(value)


def save_charts(out: Path, session: int, records: list[Record],
                predictions: list[Prediction]) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    base = records[0].esp_mid_us
    times = [(p.esp_mid_us - base) / 1e6 for p in records]
    prefix = f"session_{session:03d}"
    def chart_line(x: list[float], y: list[float], ylabel: str, title: str, filename: str) -> None:
        fig, ax = plt.subplots(figsize=(11, 4))
        ax.plot(x, y, linewidth=1)
        ax.set(xlabel="Czas od poczatku sesji [s]", ylabel=ylabel, title=title)
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        fig.savefig(out / f"{prefix}_{filename}.png", dpi=140)
        plt.close(fig)

    chart_line(times, [r.rtt_us / 1000 for r in records], "RTT [ms]",
               f"Sesja {session} — RTT", "rtt")
    drift_rows = [(t, r.drift_ppm) for t, r in zip(times, records)
                  if r.ready and r.drift_ppm is not None]
    if drift_rows:
        chart_line([x for x, _ in drift_rows], [y for _, y in drift_rows],
                   "Dryf [ppm]", f"Sesja {session} — dryf zegarow", "drift")
    rms_rows = [(t, r.rms_residual_us) for t, r in zip(times, records)
                if r.ready and r.rms_residual_us is not None]
    if rms_rows:
        chart_line([x for x, _ in rms_rows], [y for _, y in rms_rows],
                   "RMS reszt [us]", f"Sesja {session} — RMS regresji (in-sample)", "rms")
    offsets = [(t, r.b_us) for t, r in zip(times, records)
               if r.ready and r.b_us is not None]
    if offsets:
        baseline = offsets[0][1]
        chart_line([t for t, _ in offsets], [b - baseline for _, b in offsets],
                   "Zmiana b względem pierwszego modelu [us]",
                   f"Sesja {session} — zmiana wyrazu wolnego b", "offset_b")
    if predictions:
        chart_line([p.elapsed_s for p in predictions],
                   [p.error_us for p in predictions], "Reszta predykcji [us]",
                   f"Sesja {session} — predykcja kolejnego SYNC_REPORT", "prediction")
        fig, ax = plt.subplots(figsize=(9, 4))
        ax.hist([abs(p.error_us) for p in predictions], bins=min(40, max(5, int(sqrt(len(predictions))))))
        ax.set(xlabel="|Reszta predykcji| [us]", ylabel="Liczba pomiarow",
               title=f"Sesja {session} — rozklad bezwzglednych reszt")
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        fig.savefig(out / f"{prefix}_histogram.png", dpi=140)
        plt.close(fig)
    return True


def make_report(results: list[dict], rejected: int) -> str:
    lines = [
        "BENCHMARK SYNCHRONIZACJI ESP32 <-> RPi (#22)",
        "=" * 52,
        "Czasy i RTT pochodza z czterech znacznikow SYNC_REPORT.",
        "Reszta predykcji: model z poprzedniego raportu minus midpoint RPi obecnego raportu.",
        "To nie jest niezalezny pomiar bezwzglednego bledu synchronizacji.",
        "Asymetria opoznien sieci oraz zmiennosc timestampow pozostaja nieznane.",
        f"Odrzucone wadliwe/niechronologiczne wiersze CSV: {rejected}",
    ]
    for result in results:
        lines.extend([
            "", f"SESJA {result['session']}", "-" * 52,
            f"Raporty: {result['reports']} | czas: {fmt(result['duration_s'], 1)} s | "
            f"READY: {result['ready_reports']}",
            f"Przerwy >2 s: {result['gaps_over_2s']} | "
            f"najdluzsza: {fmt(result['max_gap_s'])} s",
            f"RTT [ms] mediana={fmt(result['rtt_ms']['median'])} "
            f"p95={fmt(result['rtt_ms']['p95'])} max={fmt(result['rtt_ms']['max'])}",
            f"Dryf [ppm] mediana={fmt(result['drift_ppm']['median'])} "
            f"min={fmt(result['drift_ppm']['min'])} max={fmt(result['drift_ppm']['max'])}",
            f"RMS regresji [us] mediana={fmt(result['logged_rms_residual_us']['median'])}",
            f"Predykcje walk-forward: {result['evaluated_reports']} raportow "
            f"(z filtrem RTT: {result['selected_evaluated_reports']})",
            f"Reszta predykcji [us] srednia={fmt(result['next_report_error_us']['mean'])} "
            f"mediana={fmt(result['next_report_error_us']['median'])} "
            f"odch.std={fmt(result['next_report_error_us']['std'])}",
            f"|Reszta| [us] mediana={fmt(result['next_report_abs_error_us']['median'])} "
            f"p95={fmt(result['next_report_abs_error_us']['p95'])} "
            f"max={fmt(result['next_report_abs_error_us']['max'])}",
            f"|Reszta| wybranych wg RTT [us] "
            f"p95={fmt(result['selected_next_report_abs_error_us']['p95'])}",
        ])
    lines.extend([
        "", "UWAGI:",
        "* Predykcja nie wykorzystuje biezacego raportu do wyznaczania modelu (bez przecieku).",
        "* Reszta raportu SYNC zawiera szum/asymetrie sieci; niskie P95 nie dowodzi <1 ms.",
        "* Log CSV nie zawiera historii strat pakietow IMU, licznikow overruns ani stanu kamery.",
        "* Raporty po przerwie >3 s nie sa oceniane do czasu kolejnego modelu.",
        "* Wybrane wg RTT punkty moga miec optymistyczny blad (selekcja)."
    ])
    return "\n".join(lines)



# ------- Porownanie progow RTT na tych samych raportach SYNC -------

RTT_VARIANTS_US = (1000.0, 1500.0, 2000.0)


@dataclass(frozen=True)
class ReplayRow:
    elapsed_s: float
    ready: bool
    selected: bool
    fit_samples: int
    drift_ppm: float | None
    rms_residual_us: float | None
    # Predykcja modelu z poprzedniego raportu (nigdy nie z biezacego).
    predicted_error_us: float | None


def load_synchronizer():
    """Korzysta z DOKLADNIE tej samej klasy co odbiornik laptopa."""
    # Skrypt zwykle lezy w laptop/tests, a clock_sync.py w laptop/.
    laptop_dir = Path(__file__).resolve().parent.parent
    if str(laptop_dir) not in sys.path:
        sys.path.insert(0, str(laptop_dir))
    try:
        from clock_sync import ClockSynchronizer
    except ImportError as exc:
        raise RuntimeError(
            "Nie mozna zaimportowac laptop/clock_sync.py. "
            "Umiesc ten skrypt w laptop/tests/sync_benchmark.py."
        ) from exc
    return ClockSynchronizer


def replay_variant(records: list[Record], slack_us: float, sync_cls) -> list[ReplayRow]:
    synchronizer = sync_cls(rtt_slack_us=slack_us)
    base_us = records[0].esp_mid_us
    previous: Record | None = None
    replay: list[ReplayRow] = []
    for rec in records:
        predicted_error_us: float | None = None
        if previous is not None and synchronizer.fit is not None:
            gap_s = (rec.esp_mid_us - previous.esp_mid_us) / 1e6
            if 0 < gap_s <= MAX_MODEL_AGE_S:
                predicted_error_us = (
                    synchronizer.fit.to_rpi_us(rec.esp_mid_us) - rec.rpi_mid_us
                )

        if not synchronizer.add_report(rec.t1_us, rec.t2_ns, rec.t3_ns, rec.t4_us):
            raise ValueError("Niepowodzenie odtworzenia raportu SYNC")
        fit = synchronizer.fit
        current_selected = any(
            p.esp_mid_us == rec.esp_mid_us for p in synchronizer.selected_points
        )
        replay.append(ReplayRow(
            elapsed_s=(rec.esp_mid_us - base_us) / 1e6,
            ready=fit is not None,
            selected=current_selected,
            fit_samples=fit.samples_used if fit is not None else 0,
            drift_ppm=fit.drift_ppm if fit is not None else None,
            rms_residual_us=fit.rms_residual_us if fit is not None else None,
            predicted_error_us=predicted_error_us,
        ))
        previous = rec
    return replay


def waiting_intervals(rows: list[ReplayRow]) -> dict:
    """Przyblizony czas WAITING wg raportow, bez zgadywania utraconych danych."""
    timestamps = [r.elapsed_s for r in rows]
    steps = [b - a for a, b in zip(timestamps, timestamps[1:]) if b > a]
    cadence_s = median(steps) if steps else 1.0
    first_ready_idx = next((i for i, row in enumerate(rows) if row.ready), None)
    if first_ready_idx is None:
        return {"first_ready_s": None, "interruptions": None,
                "longest_interruption_s_approx": None, "warmup_s": None}
    lengths = []
    start = None
    for i in range(first_ready_idx + 1, len(rows)):
        if not rows[i].ready:
            if start is None:
                start = i
        elif start is not None:
            lengths.append(timestamps[i] - timestamps[start])
            start = None
    if start is not None:
        lengths.append(timestamps[-1] - timestamps[start] + cadence_s)
    return {
        "first_ready_s": timestamps[first_ready_idx],
        "warmup_s": timestamps[first_ready_idx],
        "interruptions": len(lengths),
        "longest_interruption_s_approx": max(lengths, default=0.0),
    }


def summarize_variant(records: list[Record], rows: list[ReplayRow],
                      common_indices: list[int], low_rtt_us: float) -> dict:
    ready = [row for row in rows if row.ready]
    rms = [r.rms_residual_us for r in ready if r.rms_residual_us is not None]
    drift = [r.drift_ppm for r in ready if r.drift_ppm is not None]
    all_errors = [abs(r.predicted_error_us) for r in rows
                  if r.predicted_error_us is not None]
    common_errors = [abs(rows[i].predicted_error_us) for i in common_indices
                     if rows[i].predicted_error_us is not None]
    low_rtt_errors = [abs(rows[i].predicted_error_us) for i in common_indices
                      if records[i].rtt_us <= low_rtt_us
                      and rows[i].predicted_error_us is not None]
    interruptions = waiting_intervals(rows)
    return {
        "reports": len(rows),
        "ready_reports": len(ready),
        "ready_pct_reports": 100 * len(ready) / len(rows),
        "selected_pct_reports": 100 * sum(r.selected for r in rows) / len(rows),
        "first_ready_s": interruptions["first_ready_s"],
        "interruptions": interruptions["interruptions"],
        "longest_interruption_s_approx": interruptions["longest_interruption_s_approx"],
        "rms_us": describe(rms),
        "drift_ppm": describe(drift),
        "all_next_abs_error_us": describe(all_errors),
        "common_next_abs_error_us": describe(common_errors),
        "common_low_rtt_next_abs_error_us": describe(low_rtt_errors),
    }


def save_comparison_csv(path: Path, records: list[Record],
                        replay_by_slack: dict[float, list[ReplayRow]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        header = ["elapsed_s", "rtt_ms"]
        for slack in RTT_VARIANTS_US:
            label = str(int(slack))
            header += [f"ready_{label}", f"selected_{label}", f"fit_samples_{label}",
                       f"drift_ppm_{label}", f"rms_us_{label}",
                       f"walk_forward_error_us_{label}"]
        writer.writerow(header)
        for idx, rec in enumerate(records):
            line: list = [f"{(rec.esp_mid_us - records[0].esp_mid_us)/1e6:.6f}",
                          f"{rec.rtt_us/1000:.6f}"]
            for slack in RTT_VARIANTS_US:
                r = replay_by_slack[slack][idx]
                line.extend([int(r.ready), int(r.selected), r.fit_samples,
                             r.drift_ppm, r.rms_residual_us, r.predicted_error_us])
            writer.writerow(line)


def save_comparison_charts(out: Path, session: int, records: list[Record],
                           replay_by_slack: dict[float, list[ReplayRow]],
                           common_indices: list[int]) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    prefix = f"session_{session:03d}"
    labels = {1000.0: "+1 ms", 1500.0: "+1,5 ms", 2000.0: "+2 ms"}
    times = [(r.esp_mid_us-records[0].esp_mid_us)/1e6 for r in records]

    fig, ax = plt.subplots(figsize=(11, 3.5))
    for slack in RTT_VARIANTS_US:
        rows = replay_by_slack[slack]
        # Dodajemy przesuniecie wartosci dla czytelnosci pokrywajacych sie statusow.
        shift = RTT_VARIANTS_US.index(slack) * 0.035
        ax.step(times, [int(r.ready) + shift for r in rows],
                where="post", label=labels[slack], linewidth=1)
    ax.set(xlabel="Czas sesji [s]", ylabel="READY (0/1)",
           title=f"Sesja {session} — gotowosc synchronizacji dla progow RTT")
    ax.set_yticks([0, 1])
    ax.legend(loc="lower right")
    ax.grid(True, alpha=.3)
    fig.tight_layout()
    fig.savefig(out / f"{prefix}_rtt_ready.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 4))
    for slack in RTT_VARIANTS_US:
        rows = replay_by_slack[slack]
        x = [r.elapsed_s for r in rows if r.drift_ppm is not None]
        y = [r.drift_ppm for r in rows if r.drift_ppm is not None]
        ax.plot(x, y, label=labels[slack], linewidth=.95, alpha=.8)
    ax.set(xlabel="Czas sesji [s]", ylabel="Dryf [ppm]",
           title=f"Sesja {session} — porownanie dryfu")
    ax.legend()
    ax.grid(True, alpha=.3)
    fig.tight_layout()
    fig.savefig(out / f"{prefix}_rtt_drift.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 4))
    for slack in RTT_VARIANTS_US:
        rows = replay_by_slack[slack]
        x = [rows[i].elapsed_s for i in common_indices]
        y = [abs(rows[i].predicted_error_us) for i in common_indices]
        ax.plot(x, y, label=labels[slack], linewidth=.85, alpha=.7)
    ax.set(xlabel="Czas sesji [s]", ylabel="|Reszta predykcji| [us]",
           title=f"Sesja {session} — porownanie walk-forward (identyczne raporty)")
    ax.legend()
    ax.grid(True, alpha=.3)
    fig.tight_layout()
    fig.savefig(out / f"{prefix}_rtt_prediction.png", dpi=140)
    plt.close(fig)
    return True


def compare_rtt_filters(sessions: dict[int, list[Record]], rejected: int,
                        input_file: Path, out: Path, plots: bool) -> int:
    sync_cls = load_synchronizer()
    all_sessions: list[dict] = []
    charts_ok = True
    summary_rows: list[dict] = []
    lines = ["POROWNANIE FILTROW RTT — OFFLINE REPLAY ESP32 <-> RPi",
             "=" * 65,
             f"CSV: {input_file}",
             f"Odrzucone wadliwe wiersze CSV: {rejected}",
             "Progi: RTT_min +1 ms / +1,5 ms / +2 ms; okno 60 s; min. 10 punktow.",
             "READY [%] dotyczy raportow, nie ciaglego monitorowania czasu.",
             "Predykcja walk-forward wykorzystuje tylko model sprzed biezacego raportu.",
             "P95 predykcji liczony na IDENTYCZNYCH raportach dla wszystkich wariantow.",
             "To NIE jest niezalezny pomiar bezwzglednego bledu synchronizacji.",
             ""]
    for session, records in sessions.items():
        replays = {slack: replay_variant(records, slack, sync_cls)
                   for slack in RTT_VARIANTS_US}
        common_indices = [i for i in range(len(records)) if all(
            replays[s][i].predicted_error_us is not None for s in RTT_VARIANTS_US
        )]
        low_rtt_us = percentile([r.rtt_us for r in records], 25)
        assert low_rtt_us is not None
        variants = {}
        for slack in RTT_VARIANTS_US:
            key = f"{slack/1000:g}ms"
            stats = summarize_variant(records, replays[slack], common_indices, low_rtt_us)
            variants[key] = stats
            summary_rows.append({"session": session, "slack_ms": slack/1000,
                                 "common_evaluations": len(common_indices),
                                 "low_rtt_cutoff_ms": low_rtt_us / 1000,
                                 **{k: v for k, v in stats.items() if not isinstance(v, dict)},
                                 "median_rms_us": stats["rms_us"]["median"],
                                 "p95_rms_us": stats["rms_us"]["p95"],
                                 "std_drift_ppm": stats["drift_ppm"]["std"],
                                 "median_drift_ppm": stats["drift_ppm"]["median"],
                                 "p95_common_abs_error_us": stats["common_next_abs_error_us"]["p95"],
                                 "p95_common_low_rtt_abs_error_us": stats["common_low_rtt_next_abs_error_us"]["p95"],
                                 "common_low_rtt_evaluations": stats["common_low_rtt_next_abs_error_us"]["n"]})
        baseline_mismatch_ready = sum(
            replays[1000.0][i].ready != record.ready
            for i, record in enumerate(records)
        )
        all_sessions.append({"session": session, "reports": len(records),
                             "duration_s": round(records[-1].esp_mid_us/1e6 - records[0].esp_mid_us/1e6, 3),
                             "common_evaluations": len(common_indices),
                             "low_rtt_cutoff_ms": low_rtt_us / 1000,
                             "ready_mismatch_vs_logged_for_1ms": baseline_mismatch_ready,
                             "variants": variants})
        save_comparison_csv(out / f"session_{session:03d}_rtt_replay.csv", records, replays)
        if plots:
            charts_ok = (save_comparison_charts(out, session, records, replays,
                                               common_indices) and charts_ok)
        lines += [f"SESJA {session} | {len(records)} raportow | wspolne predykcje: {len(common_indices)}",
                  f"Niski RTT: 25% najszybszych raportow, prog <= {low_rtt_us/1000:.3f} ms",
                  f"Rozbieznosc READY replay/log dla +1 ms: {baseline_mismatch_ready} raportow",
                  "Wariant | READY% | Przerwy po READY | Max przerwa ~s | RMS med. us | dryf std ppm | P95 pred. us | P95 niski RTT us"]
        for row in summary_rows[-len(RTT_VARIANTS_US):]:
            lines.append(
                f"+{row['slack_ms']:g} ms | "
                f"{row['ready_pct_reports']:.2f} | {row['interruptions']} | "
                f"{fmt(row['longest_interruption_s_approx'], 2)} | "
                f"{fmt(row['median_rms_us'], 1)} | "
                f"{fmt(row['std_drift_ppm'], 2)} | "
                f"{fmt(row['p95_common_abs_error_us'], 1)} | "
                f"{fmt(row['p95_common_low_rtt_abs_error_us'], 1)}"
            )
        lines.append("")
    lines += ["UWAGI METODYCZNE:",
              "* Przerwy w READY szacowane sa na podstawie chwil raportow ~1 Hz, nie ciaglej rejestracji.",
              "* Drifty i RMS sa z modeli dopasowanych do biezacego okna; P95 predykcji jest out-of-sample.",
              "* Predykcje sa porownane tylko tam, gdzie wszystkie 3 warianty mialy poprzedni model.",
              "* Niski RTT to staly podzbior (25% najszybszych raportow) wyznaczony ze wspolnych danych.",
              "* Niski RMS i niskie P95 SYNC nie dowodza dokladnosci <=1 ms; brak zewnetrznej referencji.",
              "* Replay nie odtwarza lokalnego expire() miedzy raportami; przerwy w przeplywie sa osobno analizowane."]
    report = "\n".join(lines) + "\n"
    (out / "rtt_comparison_report.txt").write_text(report, encoding="utf-8")
    (out / "rtt_comparison_summary.json").write_text(
        json.dumps({"input_csv": str(input_file), "rejected_rows": rejected,
                    "sessions": all_sessions}, indent=2, ensure_ascii=False)+"\n",
        encoding="utf-8")
    with (out / "rtt_comparison_summary.csv").open("w", newline="", encoding="utf-8") as handle:
        if summary_rows:
            writer = csv.DictWriter(handle, fieldnames=list(summary_rows[0].keys()))
            writer.writeheader()
            writer.writerows(summary_rows)
    print(report)
    print(f"Wyniki zapisane w: {out.resolve()}")
    if plots and not charts_ok:
        print("[WARN] Nie mozna narysowac wykresow, zainstaluj matplotlib.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="CSV z receiver.py --csv, np. laptop/logs/sync.csv")
    parser.add_argument("--out", type=Path, default=Path("laptop/logs/benchmark"),
                        help="Katalog wynikow (domyslnie laptop/logs/benchmark)")
    parser.add_argument("--no-plots", action="store_true", help="Bez matplotlib / wykresow")
    parser.add_argument("--compare-rtt", action="store_true",
                        help="Offline replay modelu dla RTT slack +1, +1.5, +2 ms")
    args = parser.parse_args()

    if not args.csv.is_file():
        parser.error(f"Nie ma pliku CSV: {args.csv}")
    try:
        sessions, rejected = read_sessions(args.csv)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if not sessions:
        parser.error("Brak poprawnych raportow SYNC w CSV")

    args.out.mkdir(parents=True, exist_ok=True)
    if args.compare_rtt:
        return compare_rtt_filters(sessions, rejected, args.csv, args.out, plots=not args.no_plots)
    all_results = []
    charts_ok = True
    for session, records in sessions.items():
        result, predictions = session_result(session, records)
        all_results.append(result)
        save_predictions(args.out / f"session_{session:03d}_predictions.csv", predictions)
        if not args.no_plots:
            charts_ok = save_charts(args.out, session, records, predictions) and charts_ok
    report = make_report(all_results, rejected)
    (args.out / "report.txt").write_text(report + "\n", encoding="utf-8")
    (args.out / "summary.json").write_text(
        json.dumps({"input_csv": str(args.csv), "rejected_rows": rejected,
                    "sessions": all_results}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(report)
    print(f"\nWyniki zapisane w: {args.out.resolve()}")
    if not args.no_plots and not charts_ok:
        print("[WARN] Brak matplotlib: wykresy pominięte. Instalacja: python -m pip install matplotlib")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
