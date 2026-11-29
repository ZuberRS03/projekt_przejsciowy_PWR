# Instrukcja użytkownika — uruchomienie i obsługa trenażera

**Wersja:** 29.11.2026 · Dotyczy obecnego GUI v2 (`laptop/desktop_gui.py`) i firmware z debounce 200 ms. Wszystkie polecenia PowerShell wykonuj z **katalogu głównego projektu**, o ile nie podano inaczej.

## 1. Co jest potrzebne?

- Laptop z Windows, Python **3.10 lub nowszy**, działające połączenie Ethernet z siecią urządzeń i możliwość odbierania UDP na porcie **5000**.
- Raspberry Pi 4B z Camera Module 3, zainstalowanymi `picamera2` i `pyzmq`, z uruchamialnymi skryptami w `~/projekt/rpi`.
- Uruchomiony moduł ESP32-C3 z IMU i sygnałem spustu przez PC817; firmware wgrane z `esp32/shooting-trainer-esp32`.
- Router łączący ESP32 po Wi-Fi 2,4 GHz i pozostałe urządzenia po LAN.

W używanym stanowisku adresy to: **RPi `192.168.50.10`, laptop `192.168.50.20`, ESP32 `192.168.50.30`**. Po zmianie adresacji dostosuj konfigurację. Hasła Wi-Fi przechowuj poza publiczną dokumentacją; firmware korzysta z lokalnego pliku `include/wifi_credentials.h`.

**Bezpieczeństwo:** ustaw stanowisko tak, aby replika była skierowana w bezpiecznym kierunku, a do testów transmisji nie były potrzebne kulki. Nie ingeruj w zasilaną elektrykę repliki ani modułu pomiarowego; ich obwody rozdziela optoizolator. Laser jest osobnym urządzeniem — stosuj właściwe zasady bezpieczeństwa optycznego.

## 2. Kontrola sieci i urządzeń

### 2.1. Laptop — PowerShell

```powershell
ipconfig
ping 192.168.50.10
ping 192.168.50.30
```

Ping pomaga wykryć problem z łącznością, ale **brak odpowiedzi ICMP nie zawsze oznacza brak strumienia**. Jeśli przy poprawnej konfiguracji Windows blokuje datagramy, zezwól aplikacji Python na ruch przychodzący **UDP 5000** w sieci prywatnej.

### 2.2. Raspberry Pi — uruchomione usługi

Połącz się z RPi:

```powershell
ssh admin@192.168.50.10
```

Na Raspberry Pi:

```bash
sudo systemctl status sync-responder.service
sudo systemctl status video-sender.service
```

Obie jednostki powinny wskazywać `active (running)`. Jeżeli są zatrzymane:

```bash
sudo systemctl start sync-responder.service
sudo systemctl start video-sender.service
```

Logi diagnostyczne:

```bash
sudo journalctl -u sync-responder.service -n 50 --no-pager
sudo journalctl -u video-sender.service -n 50 --no-pager
```

O włączeniu autostartu zdecyduj na RPi po sprawdzeniu poprawności ścieżek w jednostkach (`/home/admin/projekt/rpi`). Stan autostartu możesz sprawdzić przez `systemctl is-enabled <nazwa-usługi>`. W pakiecie projektu znajdują się wzorce jednostek w `rpi/systemd/`; samo istnienie plików **nie dowodzi**, że są włączone w danej instalacji.

**Uwaga:** nie uruchamiaj `camera_check.py` ani innego programu korzystającego z kamery, gdy `video-sender.service` już ją zajmuje.

### 2.3. ESP32

Firmware wgrywa się przez PlatformIO, środowisko `dfrobot_beetle_esp32c3`, polecenia **Build** i **Upload**. Aktualne ustawienie:

```cpp
constexpr int64_t DEBOUNCE_US = 200000;  // 200 ms
```

Zasil ESP32; oczekuj połączenia z Wi-Fi oraz transmisji. **Serial Monitor nie musi być otwarty podczas normalnej pracy** — służy wyłącznie do diagnostyki (115200 baud). W razie wymiany routera lub adresacji skoryguj `LAPTOP_IP` i `RPI_IP` w `src/main.cpp`, a następnie ponownie wgraj firmware.

## 3. Instalacja i testy na laptopie

PowerShell, katalog główny `projekt_przejsciowy_PWR`:

```powershell
python --version
python -m pip install -r laptop/requirements.txt
python -m unittest discover -s laptop/tests -v
```

W `requirements.txt` znajdują się `pyzmq` (ZeroMQ) i `Pillow` (wyświetlanie obrazów). GUI korzysta z **Tkinter**, który zwykle jest dołączony do instalacji Pythona na Windows. Jeżeli nie otwiera się okno, sprawdź obecność Tkinter i sposób zainstalowania Pythona.

Dodatkowe testy kodu Raspberry Pi można wykonać na laptopie (bez prawdziwej kamery; testy stosują też sztuczny nadajnik):

```powershell
python -m unittest discover -s rpi/tests -v
```

## 4. Uruchomienie GUI

### 4.1. Bez urządzeń: tryb demonstracyjny

```powershell
python laptop/desktop_gui.py --demo
```

Oczekiwany efekt: wygenerowany obraz testowy, status `DEMO`, działający interfejs. Ten tryb **nie potwierdza** poprawności łączności z fizycznym zestawem.

### 4.2. Z rzeczywistymi urządzeniami

Po sprawdzeniu usług RPi i uruchomieniu ESP32:

```powershell
python laptop/desktop_gui.py
```

W innej konfiguracji sieci:

```powershell
python laptop/desktop_gui.py --host 0.0.0.0 --port 5000 --video tcp://192.168.50.10:5555 --sessions-dir laptop/sessions
```

**Nie uruchamiaj równolegle** `laptop/receiver.py`, `laptop/integrated_receiver.py`, `esp32/.../udp_receiver.py` ani `rpi/video_receiver.py`. Pierwsza grupa konkuruje o UDP 5000, a kilka odbiorników PULL może rozdzielać pomiędzy siebie klatki z jednego nadajnika ZeroMQ.

Po otwarciu okna sprawdź:

| Element GUI | Oczekiwane zachowanie |
|---|---|
| Obraz kamery | Pojawia się rzeczywista tarcza/stanowisko; obraz jest szary, może być ciemny |
| `ESP32` | `ONLINE`, przy napływie IMU |
| `Raspberry Pi` | `ONLINE`, gdy docierają klatki |
| `Synchronizacja` | Początkowo `WAITING`, po zebraniu odpowiednich raportów `READY` |
| `Camera FPS` | Około **120 fps** jako wartość strumienia; widoczne odświeżanie okna GUI jest wolniejsze |
| `IMU` | Około **100 próbek/s** (warto zweryfikować w terminalu F6 lub zapisie CSV) |

Początkowy stan `WAITING` jest normalny. Wyświetlenie `READY` nie stanowi jednak dowodu bezwzględnej dokładności 1 ms.

## 5. Obsługa panelu

### 5.1. Główne sekcje

- **Lewy pasek:** sterowanie pomiarem, diagnostyka i eksport.
- **Środek:** podgląd 640×360 i suwaki obrazu; poniżej lista ostatnich zdarzeń.
- **Prawa góra:** dwie ostatnie klatki SHOT lub testowego markera.
- **Prawy dół:** statusy łączności i liczników diagnostycznych.

### 5.2. Przyciski i skróty

| Element | Funkcja | Ważne ograniczenie |
|---|---|---|
| **Rozpocznij sesję** | Tworzy folder w `laptop/sessions/`, rozpoczyna zapis CSV/JSON | Dane sprzed kliknięcia nie należą do nowej sesji |
| **Zakończ sesję** | Kończy zapis, opróżnia kolejkę i tworzy `summary.json` | Nie zamyka programu ani nie zatrzymuje urządzeń |
| **Symulowany strzał / F9** | Oznacza **widoczną klatkę** jako `GUI_MARK` | Nie jest rzeczywistym SHOT, nie wysyła sygnału do ESP32 |
| **Reset synchronizacji** | Kasuje **lokalny** model zegara i odpowiedni bufor korelacji na laptopie | Nie resetuje ESP32, RPi, kamery ani `shot_id` |
| **Diagnostyka / F5** | Podaje bieżące statystyki pracy | Dane są informacyjne; nie resetuje liczników |
| **Terminal danych / F6** | Otwiera terminal kategorii UDP, IMU, SHOT, SYNC, STATUS, VIDEO, MATCH i EVENT | Ograniczony bufor tekstowy, nie zastępuje CSV |
| **Eksport ostatniej sesji** | Tworzy ZIP z ostatniej zakończonej sesji **w tym uruchomieniu GUI** | Nie eksportuje aktywnego nagrania; obrazy nie są zapisywane |
| **Wyczyść widok** | Usuwa wpisy z paneli GUI | Nie usuwa pomiarów z sesji i nie resetuje sprzętu |

Jeżeli klikniesz **Symulowany strzał** bez aktualnej klatki, marker nie zostanie utworzony. W `markers.csv` znajdziesz numer klatki, jej czas w domenie RPi i osobno czas kliknięcia w domenie laptopa. **Nie odejmuj tych dwóch czasów bez synchronizacji laptopa z RPi.**

### 5.3. Terminal F6

Otwórz terminal z paska narzędzi lub klawiszem `F6`. Kategorie:

- `IMU` — wartości akcelerometru i żyroskopu, czas ESP32;
- `SHOT` — wykryte zdarzenia i retransmisje, ID i czas;
- `SYNC` — cztery timestampy, RTT, READY, dryf i filtracja;
- `STATUS` — RSSI, łączność i `imu_overruns`;
- `VIDEO` — metadane klatek i czas sensora;
- `UDP` — nagłówki datagramów;
- `MATCH` — dobór klatki i różnica czasowa;
- `EVENT` — zdarzenia aplikacji.

Możesz odznaczać kategorie, zatrzymać automatyczne przewijanie i czyścić **widok terminala**. Filtry IMU + VIDEO oznaczają ponad 200 linii/s; jeśli interfejs zwalnia, wyłącz kategorię `VIDEO`. Po zamknięciu terminala jego tekstowe kopie strumieni nie są generowane.

### 5.4. Jasność i kontrast

Pod podglądem znajdują się suwaki jasności **1–5×** i kontrastu **0,5–3×**. Zacznij np. od jasności około 2–2,5× i kontrastu 1–1,25×, a później dopasuj do oświetlenia. Ustawienie 1,0× / 1,0× daje pierwotny wygląd.

Obraz jest czarno-biały, bo RPi wysyła tylko kanał **Y8**. Jest ciemny ze względu na ekspozycję **2 ms** i wyłączoną automatykę ekspozycji. Suwaki nie zmieniają pomiarów ani ustawień sensora. Nie zwiększaj kontrastu tak bardzo, aby znikały szczegóły lub plamka lasera była nasycona.

## 6. Rejestrowanie i eksport sesji

1. Wpisz nazwę sesji w pasku narzędzi (np. `test_koncowy_01`).
2. Kliknij **Rozpocznij sesję**.
3. Poruszaj repliką, wykonaj kilka wyraźnie oddzielonych aktywacji spustu i opcjonalnie dodaj dwa markery F9.
4. Sprawdź pojawianie się nowych pozycji `SHOT`/`MATCH` oraz obrazów po prawej.
5. Kliknij **Zakończ sesję**.
6. Kliknij **Eksport ostatniej sesji** — plik ZIP pojawi się obok folderu sesji.
7. Otwórz `summary.json` i sprawdź `dropped_rows`, `writer_error` oraz liczniki `system`.

Przykładowy katalog:

```text
laptop/sessions/2026-11-29_12-30-00/
├── metadata.json
├── imu.csv
├── shots.csv
├── frames.csv
├── sync.csv
├── matches.csv
├── status.csv
├── events.csv
├── markers.csv
└── summary.json
```

**`imu.csv` i `shots.csv` zachowują czas ESP32 nawet w stanie WAITING.** `t_rpi_ns` jest wtedy puste. `markers.csv` dotyczy tylko markerów GUI; `shots.csv` wyłącznie prawdziwych zdarzeń wejścia spustu. **Obrazy nie są archiwizowane** — do ZIP trafiają pliki liczbowe i metadane, a nie nagranie wideo.

Eksport z konsoli (również dla starszej zakończonej sesji):

```powershell
python laptop/export_session.py laptop/sessions/NAZWA_FOLDERU
```

Własna lokalizacja ZIP:

```powershell
python laptop/export_session.py laptop/sessions/NAZWA_FOLDERU --out laptop/exports/moj_test.zip
```

Jeśli `summary.json` nie istnieje, oznacza to niezamkniętą lub przerwaną sesję; eksporter jej nie spakuje. W takich przypadkach zachowane CSV mogą być niekompletne.

## 7. Alternatywny odbiornik bez GUI

Do diagnostyki lub testów automatycznych można zamiast GUI uruchomić:

```powershell
python laptop/integrated_receiver.py --record-session --session-name "test_bez_gui"
```

Albo bez pełnego zapisu sesji:

```powershell
python laptop/integrated_receiver.py --sync-csv laptop/logs/sync.csv --matches-csv laptop/logs/matches.csv
```

Program zakończ przez `Ctrl+C`, aby poprawnie zamknąć pliki. **Nie uruchamiaj go razem z GUI.**

Do analizy istniejącego CSV synchronizacji:

```powershell
python laptop/tests/sync_benchmark.py laptop/logs/test_01_stability.csv --compare-rtt --out laptop/logs/benchmark_rtt
```

Opcja `--compare-rtt` odtwarza zarejestrowane raporty i porównuje progi RTT. Wyniki nie są niezależnym pomiarem absolutnej synchronizacji.

## 8. Typowe problemy

| Objaw | Co sprawdzić |
|---|---|
| `ESP32: BRAK DANYCH` | Zasilanie ESP, Wi-Fi 2,4 GHz, `LAPTOP_IP`, zapora Windows UDP 5000, brak drugiego odbiornika |
| `Raspberry Pi: BRAK WIDEO` | `systemctl status video-sender`, `journalctl`, endpoint `--video`, połączenie LAN, brak drugiego PULL i programu zajmującego kamerę |
| `SYNC: WAITING` przez długi czas | Czy przychodzą `SYNC_REPORT` w F6; stan usługi `sync-responder`; RTT i liczbę próbek przechodzących filtr; poprawność IP RPi |
| `READY` znika okresowo | Zmienne RTT może zmniejszać liczbę próbek z wymaganego okna 60 s; nie oznacza automatycznie zerwania UDP |
| Kamera ciemna / szara | To Y8 i 2 ms ekspozycji; użyj suwaków GUI, bez modyfikowania danych źródłowych |
| Mało płynny podgląd mimo `120 FPS` | GUI pokazuje rzadsze odświeżenia niż odbiera klatek; wyłącz rozbudowany terminal i sprawdź `video_queue_drops` |
| Brak dopasowania SHOT | Czy SYNC było READY, czy napływa wideo, czy delta mieści się w 25 ms; sprawdź status w `matches.csv` |
| Jeden spust tworzy więcej niż jeden SHOT | Sprawdź wersję firmware (`DEBOUNCE_US=200000`), surowy sygnał GPIO7 i mechanikę/elektrykę repliki; duplikaty z `repeat=1/2` są normalne i odbiornik je filtruje |
| F9 nie tworzy SHOT | Prawidłowo: F9 generuje `GUI_MARK`, a nie zdarzenie spustu |
| Export nieaktywny | Najpierw zakończ sesję; przycisk eksportuje tylko ostatnią sesję bieżącego procesu |
| `dropped_rows > 0` / `writer_error != null` | Zbyt wolny dysk, brak miejsca, przeciążenie kolejki; nie uznawaj takiej sesji za kompletną |

## 9. Zakończenie pracy

1. Zakończ aktywną sesję i poczekaj na utworzenie `summary.json`.
2. Wyeksportuj ZIP i upewnij się, że plik istnieje.
3. Zamknij okno GUI zwykłym przyciskiem systemowym.
4. Wyłącz zasilanie sprzętu zgodnie z procedurą stanowiska (Raspberry Pi wyłącz systemowo, jeżeli ma być odłączane od prądu).

Przed zaliczeniem całego systemu wykonaj scenariusz i wypełnij protokół w **[FINAL_TESTS.md](FINAL_TESTS.md)**.
