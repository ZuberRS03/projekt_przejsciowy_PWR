# Architektura techniczna systemu trenażera

**Wersja opisu:** 29.11.2026 · **Podstawa:** kod z archiwum `projekt_przejsciowy_PWR(3).zip` oraz zapisane wyniki testów. Ten dokument opisuje **zaimplementowany stan**, a nie wszystkie pomysły ze starszej [specyfikacji](specyfikacja.md).

## 1. Cel i granice systemu

Zadaniem prototypu jest jednoczesne pozyskiwanie danych z modułu zamontowanego na replice oraz z kamery, a następnie sprowadzanie znaczników czasu do jednej domeny, dopasowywanie impulsów spustu do klatek i archiwizacja pomiarów.

**Zaimplementowano:** odczyt 6 osi IMU, detekcję spustu, transmisję UDP, strumień wideo, wymianę SYNC, liniowy model zegara, korelację SHOT–VIDEO/IMU, GUI i zapis CSV/JSON. **Nie zaimplementowano:** wykrywania plamki lasera, śladu celowania, kalibracji wizyjnej `C`, punktacji ani niezależnego sprzętowego pomiaru bezwzględnego błędu synchronizacji.

## 2. Schemat logiczny

```mermaid
flowchart LR
    IMU[IMU 6 osi] --> ESP[ESP32-C3\nArduino/PlatformIO]
    TRIG[Spust + PC817] --> ESP
    CAM[Camera Module 3] --> PI[Raspberry Pi 4B\nvideo_sender.py]
    ESP -- "UDP:5000\nIMU / SHOT / STATUS / SYNC_REPORT" --> PC[Laptop\nGUI / receiver / correlator]
    ESP <-- "UDP:5001/5002\nSYNC_REQ / SYNC_RESP" --> PI
    PI -- "ZeroMQ TCP:5555\nVIDEO_FRAME Y8" --> PC
    PC --> LOG[CSV + JSON\nZIP eksport]
    LASER[Laser niezależny elektrycznie] -.-> CAM
```

### Podział odpowiedzialności

| Urządzenie / moduł | Zadanie | Pliki źródłowe |
|---|---|---|
| ESP32-C3 | ISR `DATA_RDY`, odczyt IMU, timestampy, spust, debounce 200 ms, Wi-Fi i wysyłka UDP | `esp32/shooting-trainer-esp32/src/main.cpp` |
| Raspberry Pi | Odpowiedź na SYNC w zegarze monotonicznym i rejestracja/streaming klatek | `rpi/sync_responder.py`, `rpi/video_sender.py`, `rpi/camera_config.py`, `rpi/protocol.py` |
| Laptop — czas | Odbiór pakietów i model `ESP32 → RPi` | `laptop/receiver.py`, `laptop/clock_sync.py` |
| Laptop — korelacja | Bufory IMU/klatek, dopasowanie SHOT i kontrola timeoutów | `laptop/video_stream.py`, `laptop/correlation.py`, `laptop/integrated_receiver.py` |
| Laptop — aplikacja | Podgląd, karty strzałów, markery, sterowanie rejestracją i terminal | `laptop/desktop_gui.py`, `laptop/gui_backend.py` |
| Laptop — archiwizacja | Kolejka zapisu i eksport kompletnej sesji | `laptop/session_logger.py`, `laptop/export_session.py` |

Aplikacja GUI i odbiornik wiersza poleceń korzystają z tych samych podstawowych modułów. **Nie należy uruchamiać ich jednocześnie** na tym samym porcie i strumieniu.

## 3. Sprzęt i połączenia

### 3.1. Moduł ESP32

- Płytka **DFRobot Beetle ESP32-C3 V2.0.0**, framework Arduino, budowanie przez PlatformIO (`dfrobot_beetle_esp32c3`).
- IMU sprzedawany jako MPU-6050, adres I²C `0x68`, identyfikator `WHO_AM_I=0x72` (obsługiwany przez aktualny `main.cpp` poprzez `Wire.h` i bezpośrednią konfigurację rejestrów).
- Sygnał spustu przez **PC817** — separacja galwaniczna od elektryki repliki. Zegar ESP32 `esp_timer_get_time()` w mikrosekundach.
- Laser jest zasilany i sterowany niezależnie; nie jest podłączony do ESP32.

| GPIO ESP32-C3 | Sygnał | Funkcja |
|---|---|---|
| 4 | SDA | I²C IMU |
| 5 | SCL | I²C IMU |
| 6 | INT | Przerwanie gotowości próbki IMU |
| 7 | Wyjście PC817 | Przerwanie spustu na zboczu narastającym |

Odczyt IMU: około **100 Hz**, akcelerometr ±2 g, żyroskop ±250°/s, po sześć surowych wartości `int16` plus `int64 t_esp_us`. Pięć kolejnych próbek trafia do jednego datagramu IMU.

**Spust:** GPIO7 przechodzi ze stanu LOW do HIGH przy aktywacji; ISR zapisuje czas zbocza. Program akceptuje maksymalnie jedno zdarzenie w oknie **200 000 µs = 200 ms** (`DEBOUNCE_US`). Każdy unikalny SHOT otrzymuje `shot_id` i jest wysyłany trzykrotnie (powtórzenia co 5 ms). Duplikaty transmisji są odróżniane od dodatkowych zdarzeń spustu przez `shot_id`.

**Bezpieczeństwo połączeń:** nie łączyć bezpośrednio masy zasilania repliki z masą modułu ESP32 z pominięciem izolacji. Ostateczne wartości napięć, polaryzację PC817 i zgodność poziomów logicznych należy weryfikować ze schematem z `docs/` i konkretnym modułem przed zmianami sprzętowymi. Wykrywane zbocze jest **zdarzeniem elektrycznym**, a nie pomiarem czasu opuszczenia lufy przez kulkę.

### 3.2. Raspberry Pi i kamera

- **Raspberry Pi 4B**, **Camera Module 3 (IMX708)**, system Raspberry Pi OS Lite.
- Sensor pracuje w trybie **1536 × 864 przy około 120 fps**, natomiast przesyłany strumień podglądu to **640 × 360**.
- Źródło: strumień `lores` w formacie `YUV420`; do laptopa wysyłana jest **wyłącznie płaszczyzna jasności Y8** (230 400 bajtów/klatkę). Brak informacji o kolorze jest zamierzony.
- Domyślne: `ExposureTime=2000 µs`, `AnalogueGain=4`, automatyczna ekspozycja `AeEnable=False`, ręczne ogniskowanie `LensPosition=0.5` dioptrii.
- Na 120 fps sam strumień pikseli Y8 ma około **27,6 MB/s** (bez nagłówków). Odbiornik wyświetla rzadszy podgląd, natomiast metadane wszystkich zaakceptowanych klatek są używane do korelacji.
- Wysyłka działa w osobnym wątku z ograniczoną kolejką; opóźnione klatki mogą być świadomie odrzucane, aby nie zwiększać latencji.

Zmiana jasności/kontrastu w GUI modyfikuje **jedynie wyświetlaną kopię** obrazu, nie parametry kamery i nie dane pomiarowe.

## 4. Sieć i porty

Konfiguracja aktualnego stanowiska (adresy trzeba dostosować, jeśli sieć się zmieni):

| Element | Adres w sieci stanowiska | Interfejs |
|---|---|---|
| Laptop | `192.168.50.20` | Ethernet |
| Raspberry Pi | `192.168.50.10` | `eth0` |
| ESP32 | `192.168.50.30` | Wi-Fi 2,4 GHz |
| Router | `192.168.50.1` | LAN |

| Kanał | Transport | Port | Dane |
|---|---|---|---|
| ESP32 → laptop | UDP | **5000** na laptopie | IMU, SHOT, STATUS, SYNC_REPORT |
| ESP32 → Raspberry Pi | UDP | **5001** na Pi | SYNC_REQ i odpowiedź SYNC_RESP |
| Odpowiedź RPi → ESP32 | UDP | **5002** lokalnie na ESP32 | Odbiór SYNC_RESP |
| Raspberry Pi → laptop | ZeroMQ PUSH/PULL na TCP | **5555** na Pi | VIDEO_FRAME i 640×360 pikseli Y8 |

Adresy w firmware: `LAPTOP_IP` i `RPI_IP` w `src/main.cpp`; endpoint GUI: `--video tcp://<IP_RPI>:5555`; port UDP GUI: `--port 5000`. Konieczne są poprawne trasy i reguły zapory na laptopie. Nie ma połączenia urządzeń przez publiczny internet.

## 5. Format i rodzaje pakietów

Komunikaty ESP32–RPi i ESP32–laptop stosują własny protokół binarny **little-endian**: wspólny nagłówek 16 B (`magic=0x5052`, `version=1`, `type`, `seq`, `t_send`).

| Typ | ID | Zawartość |
|---|---:|---|
| `IMU` | 1 | Nagłówek, liczba próbek, zakres i 1–5 próbek (po 20 B: `t_us`, `ax`, `ay`, `az`, `gx`, `gy`, `gz`) |
| `SHOT` | 2 | `shot_id`, `t_shot_us`, numer retransmisji `repeat` (0, 1, 2) |
| `SYNC_REQ` | 3 | Żądanie od ESP32 do RPi, `t1_us` w nagłówku |
| `SYNC_RESP` | 4 | `t1_us` (echo), `t2_ns` i `t3_ns` RPi |
| `SYNC_REPORT` | 5 | Cztery znaczniki `t1_us`, `t2_ns`, `t3_ns`, `t4_us` dla laptopa |
| `STATUS` | 6 | Stan Wi-Fi, RSSI, licznik `imu_overruns`, surowe pole baterii (pomiar napięcia niezaimplementowany) |
| `VIDEO_FRAME` | 16 | ZeroMQ multipart: metadane 47 B + obraz Y8 |

Nagłówek `VIDEO_FRAME` zawiera dodatkowo: `frame_seq`, `t_sensor_ns` (`SensorTimestamp`), `exposure_us`, `frame_duration_us`, `line_time_ns`, `width`, `height`, `sensor_rows`, `format=1` (Y8). `seq` oznacza wiadomość wysłaną, zaś `frame_seq` klatkę wyznaczoną na podstawie znaczników sensora; oba liczniki pozwalają diagnozować różne rodzaje luk.

Dokładny format (rozmiary, offsety i walidacja) znajduje się w `rpi/protocol.py`, `laptop/video_stream.py`, `laptop/receiver.py` oraz w [specyfikacji protokołu](specyfikacja.md#5-protokoły-komunikacji).

## 6. Synchronizacja zegarów

### 6.1. Domeny czasowe

| Domena | Źródło | Jednostka | Zastosowanie |
|---|---|---|---|
| ESP32 | `esp_timer_get_time()` | µs od uruchomienia ESP32 | IMU, SHOT, żądanie SYNC |
| Raspberry Pi | `CLOCK_MONOTONIC` | ns | `t2`, `t3`, `SensorTimestamp` kamery |
| Laptop | lokalny zegar systemowy / monotoniczny | zależna od pola | daty sesji, zdarzenia GUI; **nie** jest referencją dla synchronizacji ESP–RPi |

Po restarcie ESP32 jego zegar zaczyna nową epokę; odbiornik rozpoznaje restart i nie miesza surowych timestampów z różnych epok.

### 6.2. Wymiana czterech znaczników czasu

```text
ESP32                             RPi
 t1 -- SYNC_REQ -----------------> t2
 t4 <-- SYNC_RESP ---------------- t3
   \__ SYNC_REPORT (t1..t4) → laptop
```

Proces odbywa się w przybliżeniu raz na sekundę. Laptop przelicza czasy RPi z ns na µs i wyznacza:

```text
x = (t1 + t4) / 2              # punkt środkowy ESP [µs]
y = (t2 + t3) / 2              # punkt środkowy RPi [µs]
RTT = (t4 - t1) - (t3 - t2)    # po sprowadzeniu jednostek do µs
```

`ClockSynchronizer` utrzymuje okno **60 s**, wybiera raporty z `RTT ≤ RTT_min + 1000 µs`, wymaga **co najmniej 10** wybranych punktów i dopasowuje regresję liniową:

```text
t_RPi_us = ref_rpi_us + a · (t_ESP_us - ref_esp_us)
dryf_ppm = (a - 1) · 1 000 000
```

Dopasowanie jest centrowane, aby ograniczyć błędy numeryczne wynikające z odległych epok. Dopóki model nie spełnia warunków, status to **WAITING**; później **READY**. Podczas WAITING surowe próbki IMU i SHOT nadal mogą zostać zapisane, ale bez przeliczonego `t_rpi_ns`.

**Istotne ograniczenie:** reszty regresji i predykcji raportów synchronizacji są diagnostyką modelu, **nie niezależnym pomiarem bezwzględnego błędu**. Asymetria opóźnień sieci może pozostać niewidoczna dla tego modelu.

### 6.3. Wynik testów synchronizacji

Na podstawie `laptop/logs/test_01_stability.csv` i `laptop/logs/benchmark_rtt/`:

- 3554 raporty w około **3556,5 s** (59 min 16 s), brak przerw między raportami powyżej 2 s.
- Filtr `RTT_min + 1 ms`: **READY w 96,45% chwil raportów**, mediana RMS regresji około **139 µs**.
- Filtr `+1,5 ms`: READY 97,36%, RMS około 216,5 µs; `+2 ms`: READY 97,50%, RMS około 267,6 µs.
- P95 bezwzględnej reszty predykcji na wspólnych raportach dla `+1 ms`: około **3,21 ms**; w podzbiorze 25% raportów o najniższym RTT: **139 µs**. Liczby te **nie** potwierdzają błędu absolutnego ≤1 ms.
- Przejściowa utrata READY przy zwiększonym RTT wynikała z liczby raportów przechodzących filtr poniżej 10; strumień raportów nadal docierał.

Pozostawiono **+1 ms** jako domyślną konfigurację. Niezależny test sprzętowy dokładności synchronizacji nie został wykonany.

## 7. Korelacja SHOT z VIDEO i IMU

1. Odbiornik tłumi retransmisje `SHOT` na podstawie `shot_id` i epoki ESP32.
2. Jeżeli synchronizacja jest READY, przelicza `t_shot_esp_us` na `t_shot_rpi_ns`.
3. Bufor klatek (domyślnie ok. 4 s) czeka na klatkę późniejszą niż chwila strzału + jeden okres klatki (mechanizm *watermark*).
4. Wybiera klatkę o minimalnej bezwzględnej różnicy do modelowanego czasu środka obrazu:

   ```text
   t_frame_center_ns = t_sensor_ns
                     + (sensor_rows / 2) · line_time_ns
                     + exposure_us · 500
                     + C
   ```

   W bieżącej wersji **`C=0`** i przyjmowany jest środkowy wiersz; dokładna lokalizacja plamki lasera i korekta kalibracyjna należą do przyszłej części wizyjnej.

5. Akceptuje dopasowanie, jeśli odległość czasu do klatki nie przekracza **25 ms**. Najbliższą próbkę IMU dołącza, jeżeli jej odległość nie przekracza **20 ms**.
6. Wynik ma status m.in. `MATCH`, `UNSYNCED`, `NO_VIDEO`, `NO_NEAR_FRAME`, `VIDEO_TIMEOUT`, `ESP_RESTART` albo `END_WITHOUT_FRAME`.

Różnica czasu SHOT–wybrana klatka wynosząca np. 1–4 ms informuje o **odległości do najbliższej klatki**, a nie o niezależnie udowodnionej dokładności zegarów.

## 8. GUI i operacje

GUI (`laptop/desktop_gui.py`) uruchamia **jeden proces odbioru** i pokazuje:

- główny podgląd kamery (wyświetlany z mniejszą częstotliwością niż odbierane 120 fps),
- dwie ostatnie klatki odpowiadające SHOT lub testowemu `GUI_MARK`,
- dziennik zdarzeń i stany ESP32/RPi/SYNC, RSSI, FPS, IMU overruns,
- przyciski Start/Stop, **Symulowany strzał (F9)**, **Reset synchronizacji**, **Diagnostyka (F5)**, **Eksport**, **Wyczyść widok**, **Terminal danych (F6)**,
- suwaki jasności i kontrastu **podglądu**.

`GUI_MARK` zapisuje numer i czas **widocznej klatki RPi** oraz osobny lokalny czas kliknięcia; **nie jest wysyłany do ESP32 i nie zwiększa liczby SHOT**. Przycisk Reset czyści **wyłącznie model synchronizacji i bufory korelacji po stronie laptopa**; nie restartuje mikrokontrolera ani Raspberry Pi.

Terminal F6 udostępnia wybrane kategorie UDP, IMU, SHOT, SYNC, STATUS, VIDEO, MATCH i EVENT. Jest podglądem bieżących danych z ograniczonym buforem RAM, nie zastępuje kompletnego zapisu sesji.

## 9. Rejestrowanie, pliki i eksport

`SessionLogger` zapisuje wiersze z ograniczonej kolejki w **oddzielnym wątku**. Zapis nie blokuje odbiornika, ale przy nadmiernym obciążeniu może wystąpić `dropped_rows > 0`, co jest raportowane (nie ukrywane). Pliki sesji trafiają do `laptop/sessions/<lokalna_data_godzina>/`.

| Plik | Najważniejsze pola / przeznaczenie |
|---|---|
| `metadata.json` | start UTC, nazwa sesji, konfiguracja, objaśnienie domen czasowych |
| `imu.csv` | `esp_epoch`, `t_esp_us`, `t_rpi_ns`, `ax/ay/az`, `gx/gy/gz`, zakres, `sync_ready` |
| `shots.csv` | `esp_epoch`, `shot_id`, `t_esp_us`, `t_rpi_ns`, `repeat`, `sync_ready` |
| `frames.csv` | `seq`, `frame_seq`, `t_sensor_ns`, `t_center_ns`, ekspozycja, okres klatki, geometria |
| `sync.csv` | surowe `t1/t2/t3/t4`, RTT, filtr, READY, `a`, `b_us`, dryf i RMS |
| `matches.csv` | status korelacji, ID SHOT, ID klatki, delta czasowa, najbliższa próbka IMU i jakość SYNC |
| `status.csv` | Wi-Fi, RSSI, `imu_overruns`, surowe pole baterii |
| `events.csv` | reset epoki ESP, start/stop/reset GUI i inne zdarzenia techniczne |
| `markers.csv` | `GUI_MARK`: ID, `source=GUI`, klatka, czas RPi, czas kliknięcia laptopa, notatka |
| `summary.json` | liczba wierszy w plikach, `dropped_rows`, `writer_error`, liczniki odbioru |

`markers.csv` jest tworzony przez wersję rejestratora obsługującą GUI; w starszych sesjach i w trybie CLI może zawierać tylko nagłówek lub nie istnieć. Obrazy wideo **nie są zapisywane do CSV ani ZIP**: w `frames.csv` są tylko metadane, a ostatnie klatki w GUI są tymczasowo buforowane w RAM.

`export_session.py` pakuje **zakończoną** sesję do ZIP; katalog sesji pozostaje na dysku. Eksport jest odrzucany, jeżeli brak `summary.json`. Przy nagłym zabiciu procesu końcowe wiersze i `summary.json` mogą nie zostać zapisane.

## 10. Weryfikacja i znane ograniczenia

W dostarczonym kodzie uruchomiono lokalnie:

- `python -m unittest discover -s laptop/tests -v` — **27 testów OK**;
- `python -m unittest discover -s rpi/tests -v` — **21 testów OK**.

Z archiwum projektu:

| Sesja | Długość | IMU | Klatki | Unikalne SHOT / MATCH | Błędy zapisu |
|---|---:|---:|---:|---:|---|
| `2026-11-28_23-30-04` | 129,075 s | 12 915 | 15 492 | 3 / 3 | 0 |
| `2026-11-28_23-37-09` | 55,339 s | 5 530 | 6 637 | 5 / 5 | 0 |
| `2026-11-28_23-55-43` | 97,190 s | 9 720 | 11 657 | 5 / 5 | 0 |
| `2026-11-29_00-15-40` (GUI) | 91,496 s | 9 165 | 10 993 | 8 / 8 + 2 markery | 0 |

W każdej z wymienionych sesji `dropped_rows=0`, `writer_error=null` i `video_missing_frame_seq=0`. Test `23-37-09` miał **5 SHOT przy deklarowanych 4 naciśnięciach** (dodatkowy impuls oddalony o ok. 114 ms). Po zwiększeniu debounce do 200 ms w teście `23-55-43` uzyskano **5 SHOT przy 5 naciśnięciach**; zachowanie jest poprawne w tym teście, ale nie jest pełną charakterystyką wszystkich możliwych zakłóceń na wejściu spustu.

Pozostałe ograniczenia:

1. Brak sprzętowego wzorca do wyznaczenia **bezwzględnej** dokładności czasu ESP32 względem RPi.
2. Brak analizy plamki laserowej i kalibracji opóźnienia/wskazania fizycznego momentu strzału.
3. JPEG/H.264 oraz kolorowy strumień nie są obsługiwane w bieżącym protokole Y8.
4. Brak zdalnego resetu ESP32/RPi; reset w GUI dotyczy tylko modelu laptopa.
5. Zachowanie mechanizmu repliki (sporadyczny ogień seryjny w trybie pojedynczym) jest osobnym zagadnieniem sprzętowym, niepotwierdzonym jako błąd transportu lub rejestratora.
6. Finalny test integracyjny według [FINAL_TESTS.md](FINAL_TESTS.md) wymaga osobnego wykonania i udokumentowania na stanowisku.

Dla konfiguracji, uruchomienia i diagnostyki zobacz [USER_GUIDE.md](USER_GUIDE.md).
