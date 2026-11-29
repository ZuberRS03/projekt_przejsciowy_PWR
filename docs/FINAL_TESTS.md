# Protokół testów końcowych systemu

**Task:** #24 — Przygotowanie procedury uruchamiania i testów końcowych systemu  
**Stan dokumentu:** 29.11.2026  
**Zakres:** ESP32, RPi, GUI laptopa, synchronizacja, korelacja i eksport; **bez** oceny trafień i wykrywania plamki lasera.

> Ten plik jest jednocześnie **instrukcją testu końcowego** i **szablonem protokołu do uzupełnienia**. Dane historyczne są zweryfikowanymi wynikami zapisanymi w archiwum projektu. Żaden niezrealizowany tutaj scenariusz końcowy nie jest z góry oznaczony jako „zaliczony”.

## 1. Metryka próby końcowej — wypełnić na stanowisku

| Pole | Wartość |
|---|---|
| Data i godzina | `...............................` |
| Osoba wykonująca | `...............................` |
| System / wersja projektu | `...............................` |
| Firmware ESP32 | `...............................` (sprawdzić debounce **200 ms**) |
| Kamera / RPi | `...............................` |
| System i Python laptopa | `...............................` |
| Sieć / IP laptop, RPi, ESP32 | `...............................` |
| Nazwa zapisanej sesji | `...............................` |
| Ścieżka ZIP z wynikami | `...............................` |
| Czas pomiaru | `...............................` |

## 2. Warunki wstępne

- [ ] Moduł ESP32 i Raspberry Pi działają; połączenia elektryczne sprawdzono przy wyłączonym zasilaniu.
- [ ] Układ repliki jest zabezpieczony na potrzeby testu, stanowisko jest bezpieczne, nie ma konieczności strzelania kulkami.
- [ ] IP i porty są zgodne z konfiguracją urządzeń: laptop UDP `5000`, RPi UDP `5001`, ZeroMQ TCP `5555`, lokalny port ESP `5002`.
- [ ] `sync-responder.service` i `video-sender.service` są aktywne na RPi.
- [ ] Nie działa drugi odbiornik laptopowy korzystający z UDP 5000 ani dodatkowy odbiornik ZeroMQ PULL.
- [ ] Jest miejsce na dysku i aplikacja ma prawo tworzyć pliki w `laptop/sessions/`.
- [ ] ESP32 ma wgrany firmware z `DEBOUNCE_US = 200000`.

Przykładowa diagnostyka (PowerShell):

```powershell
ping 192.168.50.10
ping 192.168.50.30
ssh admin@192.168.50.10
```

Na Raspberry Pi:

```bash
sudo systemctl is-active sync-responder.service
sudo systemctl is-active video-sender.service
```

## 3. Testy automatyczne — wykonano na dostarczonym kodzie

Polecenia z katalogu głównego projektu:

```powershell
python -m pip install -r laptop/requirements.txt
python -m unittest discover -s laptop/tests -v
python -m unittest discover -s rpi/tests -v
```

| Test | Wynik uzyskany podczas przygotowywania dokumentacji | Status |
|---|---|---|
| Testy odbioru, modelu czasu, korelacji, zapisu i GUI | **27/27 OK**, bez błędów | Potwierdzony lokalnie |
| Testy protokołów i komponentów Raspberry Pi (łącznie z testami lokalnej komunikacji wideo) | **21/21 OK**, bez błędów | Potwierdzony lokalnie |

Testy wykonano na kopii źródeł z przesłanego archiwum; **nie** testowały fizycznego podłączenia sprzętu. Testowanie na docelowym Raspberry Pi można dodatkowo powtórzyć poleceniem `python3 -m unittest discover -s tests -v` w katalogu `~/projekt/rpi`.

## 4. Wyniki historyczne — dowody z dostarczonego archiwum

### 4.1. Sesje z prawdziwymi urządzeniami

Poniższe liczby pochodzą z `laptop/sessions/<nazwa>/summary.json` w dostarczonym projekcie. Oznaczenie `SHOT/MATCH` to **liczby zdarzeń zapisanych i skorelowanych**, a nie niezależne potwierdzenie fizycznego strzału.

| Sesja | Czas [s] | IMU | Klatki | SHOT / MATCH | Markery GUI | Straty zapisu |
|---|---:|---:|---:|---:|---:|---:|
| `2026-11-28_23-30-04` | 129,075 | 12 915 | 15 492 | 3 / 3 | — | 0 |
| `2026-11-28_23-37-09` | 55,339 | 5 530 | 6 637 | 5 / 5 | — | 0 |
| `2026-11-28_23-55-43` | 97,190 | 9 720 | 11 657 | 5 / 5 | — | 0 |
| `2026-11-29_00-15-40` (GUI) | 91,496 | 9 165 | 10 993 | 8 / 8 | 2 | 0 |

We wszystkich czterech `summary.json` zapisano `dropped_rows=0`, `writer_error=null` i `video_missing_frame_seq=0`. Przykładowa szybkość napływu: ~100 próbek IMU/s i ~120 klatek/s.

**Historia detekcji spustu:** test `23-37-09` ujawnił 5 zdarzeń SHOT pomimo 4 zadeklarowanych naciśnięć; dwa zdarzenia były oddalone o około 114 ms przy debounce 100 ms. Firmware następnie zmieniono na **200 ms**. W sesji `23-55-43` zarejestrowano dokładnie **5 SHOT przy 5 oddzielnych aktywacjach**, wraz z przytrzymaniem spustu po ostatnim, bez dodatkowych zdarzeń. Test kontrolny przeszedł, lecz nie należy traktować go jako pełnej walidacji każdego możliwego przebiegu sygnału.

W sesji GUI `00-15-40` zapisano osiem zdarzeń SHOT i dwa znaczniki `GUI_MARK`; użytkownik zgłaszał okresowo nieoczekiwany ogień seryjny repliki, co pozostaje **osobnym ograniczeniem sprzętowym**.

### 4.2. Długi test synchronizacji

Źródła w repozytorium: `laptop/logs/test_01_stability.csv`, `laptop/logs/results/test_01/summary.json` oraz `laptop/logs/benchmark_rtt/rtt_comparison_summary.json`.

- **3554 raporty** synchronizacyjne w **3556,505 s**; brak przerw w raportach powyżej 2 s, maksymalna przerwa około 1,060 s.
- Filtr +1 ms: **96,45%** raportów z gotowym modelem, mediana RMS regresji **139 µs**, mediana dryfu około **12,37 ppm**.
- +1,5 ms: 97,36% READY, RMS 216,5 µs; +2 ms: 97,50% READY, RMS 267,6 µs.
- Wybrano **RTT_min + 1 ms** ze względu na jakość modelu mimo nieco krótszej dostępności READY.
- Spadki READY wynikały z wysokiego RTT i mniejszej liczby raportów przechodzących filtr, a nie z zaniku wszystkich raportów.
- **Nie wykonano niezależnego sprzętowego testu bezwzględnej dokładności 1 ms.** Niski RMS i małe błędy predykcji raportów nie są jego substytutem.

### 4.3. Status na początku taska #24

**Wcześniejsze testy komponentów i integracji: potwierdzone zgodnie z punktami powyżej.**  
**Jeden końcowy, kompletny przebieg testowy opisany poniżej: do wykonania i wpisania do tabeli wyników.**

## 5. Scenariusze testu końcowego — do wykonania

Zalecane: wykonaj **jedną sesję 3–5 min**, w której sprawdzisz funkcje, następnie ewentualnie **oddzielny dłuższy test 10–15 min** płynności. Wszystkie przypadki wymagające działania fizycznego zestawu wykonuj przy bezpiecznie przygotowanej replice.

### FT-01 — Uruchomienie usług i komunikacji

**Kroki:** sprawdź status dwóch usług RPi, podłącz ESP32, uruchom `python laptop/desktop_gui.py`.  
**Oczekiwane:** obraz 640×360 i statusy `ESP32 ONLINE`, `RPi ONLINE`; w diagnostyce napływ IMU i VIDEO.  
**Dowód:** zrzut GUI + status usług.

### FT-02 — Aktywność IMU i strumienia wideo

**Kroki:** rozpocznij sesję, poruszaj modułem; obserwuj odczyty IMU w terminalu F6 i obraz.  
**Oczekiwane:** nominalnie ~100 próbek IMU/s i ~120 klatek/s, zmieniające się wartości osi; brak trwałego wzrostu `imu_overruns`, `video_queue_drops` i brak utrat `frame_seq` podczas stabilnego odcinka.  
**Dowód:** `imu.csv`, `frames.csv`, `summary.json` + ekran statusów.

### FT-03 — Synchronizacja i jakość diagnostyczna

**Kroki:** uruchom GUI; poczekaj na `READY`; w terminalu wyświetl `SYNC`.  
**Oczekiwane:** poprawna wymiana `t1–t4`, rozsądne RTT i przejście `WAITING → READY`; brak błędnych/ujemnych RTT.  
**Dowód:** `sync.csv` i ekran GUI.  
**Uwaga:** **nie** zaliczaj tutaj kryterium absolutnego błędu ≤1 ms — wymaga oddzielnej metody referencyjnej.

### FT-04 — Detekcja pięciu oddzielnych aktywacji spustu

**Kroki:** przy `READY` wykonaj **dokładnie 5** wyraźnie oddzielonych aktywacji, np. co 5–10 s. Po ostatniej aktywacji możesz chwilę przytrzymać spust.  
**Oczekiwane:** dokładnie 5 **unikalnych** SHOT w `shots.csv`, bez fałszywych dodatkowych identyfikatorów; retransmisje tego samego `shot_id` nie są liczone jako nowe SHOT.  
**Dowód:** liczba wierszy w `shots.csv`, odstępy `t_esp_us`.

### FT-05 — Korelacja SHOT z kamerą i IMU

**Kroki:** wykonaj FT-04, a następnie zatrzymaj sesję.  
**Oczekiwane:** dla każdego wykrytego SHOT przy sprawnej synchronizacji i kamerze wynik `MATCH` oraz numer klatki w `matches.csv`; w GUI pojawiają się dwa ostatnie odpowiednie obrazy. Dopuszczalny próg algorytmu: `|t_frame_center − t_shot_RPi| ≤ 25 ms`.  
**Dowód:** `shots.csv`, `matches.csv`, zrzut panelu strzałów.  
**Uwaga:** niewielka różnica do klatki nie dowodzi absolutnej dokładności obu zegarów.

### FT-06 — Ręczny marker GUI

**Kroki:** przy aktywnej sesji naciśnij **F9 dwa razy** w odstępie kilku sekund.  
**Oczekiwane:** **2 nowe rekordy** `source=GUI` w `markers.csv`; obrazy oznaczonych klatek po prawej; liczba SHOT **nie wzrasta** z powodu F9.  
**Dowód:** `markers.csv`, `shots.csv`, zrzut GUI.

### FT-07 — Reset lokalnego modelu synchronizacji

**Kroki:** w trakcie transmisji naciśnij **Reset synchronizacji**.  
**Oczekiwane:** status przejściowo `WAITING`, potem `READY` po kolejnych raportach; ESP32 i kamera nadal dostarczają dane; w `events.csv` zdarzenie `GUI_SYNC_RESET`, jeżeli sesja nagrywana.  
**Dowód:** `events.csv`, `sync.csv`, zapis statusów.  
**Nie oczekuj:** restartu ESP32/RPi, zerowania `shot_id` ani resetu kamery.

### FT-08 — Terminal danych i podgląd

**Kroki:** otwórz **F6**, sprawdź kategorie IMU, SHOT, SYNC, VIDEO i STATUS, wyłącz wybraną kategorię, użyj pauzy/przewijania. Ustaw jasność i kontrast GUI, następnie przywróć ustawienia 1×/1×.  
**Oczekiwane:** filtrowanie działa, podgląd jaśnieje/zmienia kontrast, liczba próbek i zawartość plików pomiarowych nie zależą od regulacji obrazu.  
**Dowód:** zrzut terminala i panelu obrazu.

### FT-09 — Zatrzymanie sesji i integralność plików

**Kroki:** kliknij **Zakończ sesję**. Otwórz folder wynikowy.  
**Oczekiwane:** obecne wymagane CSV i JSON; `summary.json` istnieje; **`dropped_rows=0` oraz `writer_error=null`**; liczby `written_rows` odpowiadają rzeczywistej liczbie wierszy danych (bez nagłówków).  
**Dowód:** folder sesji i `summary.json`.

### FT-10 — Eksport ZIP i ponowny odczyt

**Kroki:** kliknij **Eksport ostatniej sesji**, otwórz ZIP i porównaj z folderem źródłowym; ewentualnie użyj CLI `export_session.py`.  
**Oczekiwane:** ZIP zawiera wszystkie pliki CSV/JSON zakończonej sesji; dane nie zostały uszkodzone. Pliki graficzne nie muszą istnieć (system zapisuje metadane klatek).  
**Dowód:** ZIP z testu końcowego.

### FT-11 — Dłuższy test interfejsu (zalecany)

**Kroki:** utrzymuj aplikację i zapis przez **10–15 minut**, obserwując FPS, statusy, terminal i liczniki.  
**Oczekiwane:** brak zawieszenia GUI; akwizycja i zapisywanie trwają; nie narastają nieakceptowalne straty. Długie odstępstwa RTT/READY trzeba odnotować, nawet jeśli aplikacja odzyskała gotowość.  
**Dowód:** `summary.json`, pliki CSV, notatka z obserwacji.

### FT-12 — Zachowanie przy braku urządzeń (opcjonalny test odporności)

**Kroki:** w osobnej próbie sprawdź GUI bez wideo (kontrolowany stop `video-sender.service`) lub bez ESP32, po czym przywróć usługi.  
**Oczekiwane:** GUI sygnalizuje `BRAK WIDEO` albo `BRAK DANYCH`, nie przedstawia niezsynchronizowanych SHOT jako poprawnych `MATCH`, po przywróceniu źródła odbiór wraca.  
**Dowód:** zrzuty/zdarzenia diagnostyczne.  
**Uwaga:** nie jest to wymagane do minimalnej demonstracji funkcjonalnej, ale poprawia ocenę odporności.

## 6. Karta wyników — uzupełnić po testach

| ID | Sprawdzany obszar | Wynik (OK / NIE / N/D) | Ścieżka dowodu / uwagi |
|---|---|---|---|
| FT-01 | Uruchomienie i dostępność | **DO WYKONANIA** | |
| FT-02 | IMU + kamera | **DO WYKONANIA** | |
| FT-03 | Synchronizacja | **DO WYKONANIA** | |
| FT-04 | 5 oddzielnych SHOT | **DO WYKONANIA** | |
| FT-05 | MATCH i prawidłowe klatki | **DO WYKONANIA** | |
| FT-06 | 2 markery GUI | **DO WYKONANIA** | |
| FT-07 | Reset lokalny SYNC | **DO WYKONANIA** | |
| FT-08 | Terminal i regulacja obrazu | **DO WYKONANIA** | |
| FT-09 | Zamknięcie i integralność zapisu | **DO WYKONANIA** | |
| FT-10 | Eksport ZIP | **DO WYKONANIA** | |
| FT-11 | Próba dłuższa | **DO WYKONANIA** | |
| FT-12 | Odporność na brak źródła | **DO WYKONANIA (opcjonalnie)** | |

### Sprawdzenie `summary.json`

Zweryfikuj co najmniej:

```json
{
  "dropped_rows": 0,
  "writer_error": null,
  "written_rows": {
    "imu": "liczba > 0",
    "shots": "5 dla FT-04",
    "frames": "liczba > 0",
    "matches": "5 dla FT-05",
    "markers": "2 dla FT-06"
  },
  "system": {
    "video_missing_frame_seq": 0,
    "udp_missing_seq": 0,
    "video_queue_drops": 0
  }
}
```

To **ilustracja wymaganych pól/wartości**, a nie dosłowny plik JSON do wygenerowania. Liczniki `system` i dokładny zestaw pól zależą od trybu GUI/CLI; w praktyce odczytaj wartości ze swojego pliku. W `written_rows` sprawdź liczby, a nie tekstowe opisy z ilustracji. Jeżeli wystąpią straty, zanotuj je i oceń wpływ na test, zamiast ukrywać wynik.

## 7. Kryterium zamknięcia #24

Task #24 można uznać za zakończony, gdy:

- [ ] Dokumentacja (README, ARCHITECTURE, USER_GUIDE, FINAL_TESTS) jest w projekcie i wskazuje aktualne pliki oraz komendy.
- [ ] Testy jednostkowe są uruchomione i zapisano wyniki.
- [ ] Wykonano i udokumentowano **co najmniej FT-01 do FT-10** na fizycznym stanowisku.
- [ ] Zapisano ZIP z końcowej sesji i zrzut ekranu aplikacji.
- [ ] Rozbieżności oraz ograniczenia (zwłaszcza **brak niezależnego pomiaru bezwzględnego błędu ≤1 ms**) zostały jawnie opisane.
- [ ] Wprowadzono do tabeli wyniki rzeczywiste, a nie wyłącznie wyniki historyczne.

**Decyzja o zamknięciu:** `................................................`  
**Data:** `...................` · **Uwagi:** `................................................`

## 8. Ważne ograniczenie interpretacyjne

System demonstracyjny dowodzi poprawności **przepływu danych, rejestrowania zdarzeń, synchronizacji modelowej i korelacji do klatki** w badanych warunkach. Nie dowodzi jeszcze rzeczywistego czasu wystrzału, wykrywania trafienia na tarczy ani bezwzględnego błędu synchronizacji na poziomie 1 ms. Prace te należą do kolejnego etapu rozwoju trenażera.
