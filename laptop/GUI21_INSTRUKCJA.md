# Task #21 — GUI demonstracyjne trenażera

## Zakres pierwszej wersji

GUI działa bez zmiany firmware ESP32 ani usług Raspberry Pi. Korzysta z **tego samego**
`IntegratedUdpReceiver`, `ClockSynchronizer`, `Correlator`, `SessionLogger` co
poprzednie zadania. Zamiast drugiej aplikacji podsłuchującej strumień uruchamiany
jest **jeden proces** `desktop_gui.py`.

- Podgląd obrazu Y8 z kamery, odświeżanie GUI ~15–17 fps; kamera nadal przesyła ~120 fps i wszystkie jej metadane uczestniczą w korelacji.
- Dwa ostatnie zdarzenia SHOT / znaczników testowych: obraz właściwej klatki + wynik MATCH.
- Pasek narzędzi: Start / Stop sesji, **Symulowany strzał [F9]**, Reset synchronizacji, Diagnostyka [F5], Eksport ZIP, Wyczyść widok.
- Statusy ESP32, RPi, zegara, FPS, RSSI, IMU overruns oraz strumień zdarzeń.
- Rejestrator #23 zapisuje strumienie CSV/JSON; znaczniki testowe trafiają dodatkowo do `markers.csv`.

**Semantyka przycisków:**

- **Symulowany strzał**: `GUI_MARK`, z czasem środka **widocznej w oknie** klatki w zegarze RPi, `frame_seq` i osobnym timestampem kliknięcia w zegarze laptopa. To **nie jest** fizyczne zdarzenie SHOT; nie jest wysyłany pakiet do ESP32. Czasu kliknięcia laptopa nie traktujemy jako zsynchronizowanego z RPi. W `markers.csv` jest odrębna kolumna `source=GUI`.
- **Reset synchronizacji**: czyści **wyłącznie model laptopa** i bufor IMU do dopasowań. ESP32, jego `shot_id`, kamera i jej strumień nie są restartowane. Model wróci do READY po nowych raportach SYNC. Nie należy traktować tego przycisku jako restartu urządzenia.
- **Wyczyść widok**: czyści panel wyników, nie usuwa pomiarów i nie resetuje liczników.
- **Start/Stop**: aktywuje/dezaktywuje zapis sesji. Gdy nie nagrywasz, możesz nadal oglądać obraz oraz dopasowania w pamięci, ale nie są archiwizowane.
- **Eksport**: eksportuje *ostatnią zakończoną w tej instancji* sesję CSV/JSON do ZIP, bez obrazów. Obrazy w dwóch kartach GUI żyją wyłącznie w RAM.

## Uruchomienie

Pracuj w **głównym katalogu projektu**. Na laptopie (Windows, PowerShell):

```powershell
python -m pip install -r laptop/requirements.txt
python -m unittest discover -s laptop/tests -v
# Najpierw layout bez urządzeń:
python laptop/desktop_gui.py --demo
# Produkcyjnie z ESP32 i Raspberry Pi:
python laptop/desktop_gui.py --video tcp://192.168.50.10:5555
```

W trybie realnym ESP32 wysyła UDP na port laptopa **5000**, a RPi nadaje obrazy ZeroMQ na `tcp://192.168.50.10:5555`. Upewnij się, że działają usługi `sync-responder.service` i `video-sender.service` na Raspberry Pi.

**WAŻNE:** zakończ przedtem `laptop/integrated_receiver.py`, `laptop/receiver.py` oraz wszelkie inne odbiorniki ZeroMQ: inaczej wystąpi konflikt o port UDP lub rozdzielanie strumienia klatek na kilku odbiorców.

W przypadku innego IP RPi użyj `--video tcp://ADRES_RPI:5555`; dla innego portu ESP `--port 5000`. Katalog wyników: `laptop/sessions` lub `--sessions-dir`. GUI uruchamiaj na komputerze z pulpitem graficznym — Tkinter jest zwykle częścią instalacji Pythona w Windows.

## Test na zestawie

1. Uruchom GUI; poczekaj na podgląd 640×360 i statusy urządzeń `ONLINE`, zegara `READY` (na początku przez kilkanaście sekund `WAITING`).
2. Kliknij **Rozpocznij sesję**. Poruszaj repliką i wykonaj 3 pojedyncze naciśnięcia spustu; sprawdź 3 wyniki na liście oraz dwa obrazy po prawej.
3. Kliknij **Symulowany strzał**: w panelu pojawi się `Test #...`; w `markers.csv` będzie znacznik klatki i timestamp, ale **licznik SHOT nie zwiększy się**.
4. Kliknij **Diagnostyka** i obserwuj strumień statusów.
5. Kliknij **Reset synchronizacji**: status powinien zmienić się na `WAITING`, a następnie `READY`. Kamera nadal pokazuje klatki; nie resetuje to ESP.
6. **Zakończ sesję**, wybierz **Eksport ostatniej sesji**. Sprawdź `summary.json` (`writer_error=null`, `dropped_rows=0`) oraz `shots.csv`, `matches.csv`, `frames.csv`, `imu.csv`, `markers.csv`.
7. Sprawdź test 10–15-minutowy płynności GUI i ewentualne `video_queue_drops`.

## Znane ograniczenia / dalszy etap

- To GUI **nie wykrywa ani nie rysuje śladu lasera** — ten obszar pozostaje w części przetwarzania obrazu.
- Nie wysyła komend do ESP32/RPi; dla zdalnego restartu, ponownej kalibracji lub zmiany trybów potrzebna będzie osobno uzgodniona, uwierzytelniona ścieżka sterowania. Zdalnego restartu urządzeń nie należy wykonywać przez niezweryfikowane wiadomości UDP.
- Piksele są buforowane tylko tymczasowo: ostatnie 160 klatek (około 37 MB przy 640×360). Nie ma zapisu pełnego strumienia ani screenshotów do ZIP; rekordy SHOT i znaczniki testowe zachowują numery i timestampy klatek.
- Komunikacja `SYNC` oparta na modelu z #14; RMS regresji nie dowodzi bezwzględnej dokładności 1 ms.
- Układ graficzny wymaga sprawdzenia na Windows i na docelowej rozdzielczości ekranu (testy automatyczne obejmują backend, nie renderowanie okna w środowisku bez wyświetlacza).

## Aktualizacja GUI v2 — terminal danych i rozjaśnianie podglądu

### Terminal danych [F6]

Przycisk **Terminal danych [F6]** w lewym pasku otwiera dodatkowe okno.
Zawiera filtry:

- **IMU** — każda odebrana próbka, `t_ESP` i sześć surowych wartości int16;
- **SHOT** — zdarzenia i retransmisje, ID i znacznik czasu ESP32;
- **SYNC** — cztery timestampy, RTT, wybranie przez filtr, READY i dryf;
- **STATUS** — RSSI, stan Wi-Fi i licznik `imu_overruns`;
- **VIDEO** — metadane każdej zaakceptowanej klatki (seq, timestamp RPi, ekspozycja itd.);
- **UDP** — nagłówki datagramów ESP32 (typ, seq, czas wysyłki);
- **MATCH** — wynik korelacji strzału z klatką;
- **EVENT** — komunikaty GUI i diagnostyki.

Terminal pokazuje wszystkie *odebrane dane liczbowe i metadane*, jeśli ich filtr jest aktywny,
ale nie drukuje setek kilobajtów binarnych pikseli każdej klatki.
Przy zamkniętym oknie terminal **nie generuje tekstowych kopii strumieni**.
Zawartość terminala jest przechowywana w ograniczonym buforze pamięci i nie zastępuje
pełnych plików CSV z mechanizmu rejestracji #23.
Przy długiej pauzie podglądu najstarsze linie mogą wypaść z bufora; po wznowieniu
pojawia się licznik pominiętych linii. Zaznaczenie `VIDEO` i `IMU` jednocześnie oznacza
ponad 200 linii/s, więc do wygodnej analizy poszczególnych strumieni można wyłączać filtry.

### Regulacja obrazu

Pod kamerą są suwaki **Jasność podglądu** (1–5×) i **Kontrast** (0,5–3×).
Działają po stronie laptopa na kopii obrazu *wyświetlanej w GUI*, w tym na dwóch ostatnich
klatkach po prawej. Nie zmieniają firmware, ekspozycji kamery, czasów klatek,
surowych pikseli ZeroMQ ani plików pomiarowych i korelacji.
Przy nadmiernym rozjaśnieniu plamka lasera może ulec wizualnemu nasyceniu;
zawsze można wrócić do ustawień `1.0` i `1.0`.

**Dlaczego obraz jest szary i ciemny?** `rpi/video_sender.py` wysyła wyłącznie
8-bitową płaszczyznę Y obrazu YUV420 (230400 B/klatkę w 640×360); GUI nie otrzymuje
kanałów barwy. Domyślna ekspozycja kamery na RPi wynosi 2000 µs (2 ms) przy 120 fps,
`AnalogueGain=4` i `AeEnable=False`, więc obraz jest ciemniejszy niż w automatycznym podglądzie.
Kolor wymagałby zmian protokołu, nadajnika na RPi i odbiornika na laptopie. Nie jest
potrzebny do zadania synchronizacji i znacznika strzału.

### Instalacja aktualizacji

Podmień pliki `laptop/desktop_gui.py`, `laptop/gui_backend.py`,
`laptop/tests/test_gui21.py` i `laptop/GUI21_INSTRUKCJA.md` z paczki v2.
Nie należy zmieniać plików ESP32 i RPi. Testy:

```powershell
python -m unittest discover -s laptop/tests -v
python laptop/desktop_gui.py --demo
python laptop/desktop_gui.py
```

Wraz z v2 przetestowano 27 przypadków jednostkowych/integracyjnych oraz
uruchomienie okna terminala i regulacji podglądu na wirtualnym ekranie.
Test przepustowości okna z prawdziwymi 100 Hz IMU i 120 FPS wideo należy
potwierdzić na stanowisku. W razie spadków FPS można wyłączyć filtr `VIDEO`
w terminalu (nie w odbiorniku).
