# Trenażer strzelecki — projekt przejściowy PWr

Prototyp systemu do rejestrowania ruchu repliki, zdarzeń spustu i obrazu tarczy oraz do ich **korelacji czasowej**. System korzysta z **ESP32-C3**, **Raspberry Pi 4B z Camera Module 3** i **laptopa z aplikacją desktopową**.

> **Stan na 29.11.2026:** zaimplementowano komunikację, synchronizację, dopasowanie zdarzenia spustu do klatki, eksport sesji i GUI demonstracyjne. Wykrywanie plamki lasera, odtwarzanie toru celowania i ocena trafień **nie są jeszcze zaimplementowane**. Dokładność bezwzględna synchronizacji na poziomie 1 ms **nie została niezależnie potwierdzona**.

## Szybki start

1. Podłącz urządzenia do wydzielonej sieci i włącz zasilanie ESP32 oraz Raspberry Pi.
2. Sprawdź na Raspberry Pi, czy działają usługi `sync-responder.service` i `video-sender.service`.
3. W PowerShell, **w głównym katalogu projektu**:

   ```powershell
   python -m pip install -r laptop/requirements.txt
   python laptop/desktop_gui.py
   ```

4. Poczekaj na podgląd kamery i status synchronizacji `READY`, a następnie rozpocznij rejestrację z lewego paska narzędzi.
5. Po sesji wybierz **Zakończ sesję** i **Eksport ostatniej sesji**. Pliki CSV/JSON zostaną zapisane w `laptop/sessions/`.

Do obejrzenia interfejsu **bez sprzętu**:

```powershell
python laptop/desktop_gui.py --demo
```

Pełna instrukcja, konfiguracja urządzeń i rozwiązywanie problemów: **[Instrukcja użytkownika](docs/USER_GUIDE.md)**.

## Architektura w skrócie

```text
  Replika / moduł pomiarowy                    Raspberry Pi 4B
  ESP32-C3 + IMU + optoizolator               Camera Module 3
           |                                         |
           | UDP 5000: IMU, SHOT, STATUS, SYNC      | ZeroMQ TCP 5555:
           |                                         | VIDEO_FRAME (Y8)
           +-----------------+-----------------------+
                             |
                           LAPTOP
                     GUI + synchronizacja
                     + korelacja + zapis

  ESP32 <-------- UDP 5001 / 5002 --------> Raspberry Pi
              wymiana znaczników czasu
```

| Element | Parametry obecnej implementacji |
|---|---|
| ESP32-C3 | IMU ok. 100 Hz, 6 osi `int16`; detekcja spustu na GPIO7, debounce **200 ms** |
| Raspberry Pi | Kamera 120 fps; przesyłany obraz **640 × 360 Y8**, 8-bitowa skala szarości |
| Synchronizacja | RPi jako domena odniesienia (`CLOCK_MONOTONIC`); ESP32 → RPi, model liniowy z filtrowanych raportów |
| Laptop | UDP 5000 + ZeroMQ PULL, GUI Tkinter/Pillow, rejestrator sesji CSV/JSON i eksport ZIP |
| Podgląd | Obraz na żywo, dwa ostatnie zdarzenia z właściwymi klatkami, statusy i terminal F6 |

Przykładowe adresy z obecnej konfiguracji stanowiska: ESP32 `192.168.50.30`, Raspberry Pi `192.168.50.10`, laptop `192.168.50.20`. Są konfiguracyjne — po zmianie sieci należy je zaktualizować w odpowiednich urządzeniach i argumentach aplikacji.

## Dokumentacja

| Dokument | Zawartość |
|---|---|
| **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** | Architektura, hardware, protokoły, znaczniki czasu, korelacja i format danych |
| **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)** | Uruchomienie krok po kroku, obsługa GUI, sesje, eksport i diagnostyka |
| **[docs/FINAL_TESTS.md](docs/FINAL_TESTS.md)** | Protokół testów końcowych i wyniki już wykonanych prób |
| [docs/specyfikacja.md](docs/specyfikacja.md) | Wcześniejsza specyfikacja i założenia projektowe; niektóre rozdziały opisują **plany**, a nie aktualny kod |
| [docs/przeglad_literatury.md](docs/przeglad_literatury.md) | Przegląd literatury |
| [esp32/README.md](esp32/README.md) | Firmware, połączenia i testy modułu ESP32 |
| [rpi/README.md](rpi/README.md) | Kamera, usługi i testy Raspberry Pi |
| [laptop/README.md](laptop/README.md) | Narzędzia odbioru, korelacji i zapisu |
| [laptop/GUI21_INSTRUKCJA.md](laptop/GUI21_INSTRUKCJA.md) | Szczegółowy opis GUI, terminala i regulacji podglądu |

## Wybrane pliki

```text
projekt_przejsciowy_PWR/
├── README.md
├── docs/
│   ├── ARCHITECTURE.md
│   ├── USER_GUIDE.md
│   ├── FINAL_TESTS.md
│   ├── specyfikacja.md
│   └── przeglad_literatury.md
├── esp32/
│   └── shooting-trainer-esp32/src/main.cpp
├── rpi/
│   ├── sync_responder.py
│   ├── video_sender.py
│   └── systemd/
└── laptop/
    ├── desktop_gui.py
    ├── gui_backend.py
    ├── clock_sync.py
    ├── correlation.py
    ├── integrated_receiver.py
    ├── session_logger.py
    ├── export_session.py
    ├── tests/
    └── sessions/                 # lokalne wyniki sesji
```

## Testy

```powershell
python -m unittest discover -s laptop/tests -v
python -m unittest discover -s rpi/tests -v
```

Na dostarczonej wersji kodu potwierdzono lokalnie **27/27 testów laptopa** i **21/21 testów modułów RPi**. W historii projektu znajdują się również rzeczywiste sesje z IMU ~100 Hz i kamerą ~120 fps oraz długi test synchronizacji (~59 min). Szczegóły, ograniczenia i **osobny scenariusz końcowej próby end-to-end do wykonania na stanowisku** opisano w [FINAL_TESTS.md](docs/FINAL_TESTS.md).

**Uwaga dotycząca sprzętu:** zdarzenie `SHOT` oznacza wykrytą aktywację elektryczną spustu, nie fizyczny moment wystrzelenia kulki. Laser pozostaje niezależny od obwodu ESP32. Podczas testów repliki należy zachować odpowiednie środki bezpieczeństwa.
