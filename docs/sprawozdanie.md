# Sprawozdanie końcowe z projektu przejściowego

**Temat:** Opracowanie i realizacja systemu akwizycji, komunikacji i synchronizacji danych na potrzeby trenażera strzeleckiego

**Politechnika Wrocławska — rok akademicki 2026/2027**

## 1. Wstęp

Trening strzelecki wymaga nie tylko oceny końcowego wyniku, ale również analizy przebiegu czynności poprzedzających zarejestrowanie strzału. Informacja o położeniu punktu celowania, ruchu repliki oraz chwili aktywacji spustu pozwala rozpatrywać zachowanie użytkownika w szerszym kontekście niż w przypadku analizy samej tarczy. Pozyskanie takich informacji wymaga jednak współpracy kilku źródeł pomiarowych, których dane są generowane niezależnie.

W ramach projektu przejściowego opracowano prototyp infrastruktury pomiarowo-komunikacyjnej trenażera wykorzystującego replikę ASG. System składa się z modułu z mikrokontrolerem ESP32-C3 i jednostką inercyjną, kamery współpracującej z Raspberry Pi oraz komputera centralnego odpowiedzialnego za odbiór i łączenie danych. Każde urządzenie realizuje odrębne zadania, a dane pomiarowe i obrazowe są przesyłane przez lokalną sieć komputerową.

Podstawowym problemem rozpatrywanym w projekcie jest zapewnienie wspólnej podstawy czasowej dla pomiarów pochodzących z różnych urządzeń. Ze względu na niezależne zegary, zmienne opóźnienia transmisji oraz różne częstotliwości akwizycji chwila odebrania danych przez komputer nie stanowi wiarygodnej informacji o chwili ich powstania. Konieczne jest zatem oznaczanie danych czasem u źródła, estymacja relacji pomiędzy zegarami oraz odpowiednie buforowanie strumieni.

## 2. Cel i zakres projektu

Celem projektu było zaprojektowanie, wykonanie i zweryfikowanie prototypu systemu umożliwiającego jednoczesne pozyskiwanie danych inercyjnych, zdarzeń spustu oraz klatek obrazu, a następnie ich przesyłanie i korelację czasową na komputerze centralnym.

Zakres prac obejmował:

- przegląd literatury dotyczącej transmisji danych, synchronizacji zegarów oraz systemów wbudowanych;
- opracowanie specyfikacji i architektury systemu;
- wykonanie oraz uruchomienie modułu pomiarowo-komunikacyjnego ESP32;
- konfigurację kamery i oprogramowania Raspberry Pi;
- implementację mechanizmów komunikacji, synchronizacji, odbioru i korelacji danych;
- przygotowanie aplikacji demonstracyjnej oraz zapisu i eksportu sesji pomiarowych;
- przeprowadzenie testów funkcjonalnych, wydajnościowych i stabilnościowych.

Projekt koncentruje się na przygotowaniu infrastruktury pomiarowej. Automatyczna detekcja plamki lasera, rekonstrukcja trajektorii punktu celowania, kalibracja przestrzenna obrazu i ocena techniki strzeleckiej pozostają poza zakresem zrealizowanej części projektu.

## 3. Przegląd literatury

Przegląd opracowano na podstawie 14 pozycji zgromadzonych w pierwszym etapie projektu (`przeglad_literatury.md`). Obejmuje on publikacje naukowe, podręczniki oraz dokumentację techniczną. Literaturę uporządkowano według problemów projektowych: transmisji danych, synchronizacji czasowej, akwizycji pomiarów i realizacji systemu wbudowanego.

### 3.1. Protokoły komunikacyjne i transmisja bezprzewodowa

Kirilov i współautorzy [1] porównali MQTT, CoAP i HTTP w lokalnym środowisku IoT wykorzystującym mikrokontrolery ESP32-C6 i ESP32-S3. W badanych konfiguracjach najniższe średnie opóźnienia transakcji uzyskano dla CoAP, następnie MQTT, a najwyższe dla HTTP. Badanie dotyczyło jednak przede wszystkim pojedynczych transakcji, a nie ciągłego strumieniowania danych. Wyniki uzasadniają rozważenie lekkich protokołów w przypadku niewielkich wiadomości telemetrycznych, lecz nie zastępują pomiarów na docelowym stanowisku.

Levush i Luchechko [2] przedstawili ocenę ESP-NOW w zastosowaniach wymagających małych opóźnień. Badania wskazują, że niskiej typowej wartości opóźnienia mogą towarzyszyć sporadyczne znacznie większe opóźnienia. Z punktu widzenia projektu ważna jest zatem analiza nie tylko wartości średnich, lecz również median, percentyli oraz wartości skrajnych. ESP-NOW rozważano jako alternatywę, jednak jego wykorzystanie z Raspberry Pi wymagałoby dodatkowego rozwiązania pośredniczącego.

Podręcznik Petersona i Daviego [6] przedstawia podstawy architektury sieci komputerowych oraz właściwości protokołów transportowych. Umożliwia ocenę kompromisu pomiędzy niezawodnością dostarczenia danych, narzutem komunikacyjnym i opóźnieniami. Na tej podstawie uzasadniono oddzielny dobór transportu dla niewielkich pakietów pomiarowych i strumienia obrazu o dużej przepustowości.

### 3.2. Synchronizacja czujników i zegarów

Malawski, Kapela i Krupa [3] analizowali synchronizację danych z zewnętrznych jednostek inercyjnych i kamery urządzenia mobilnego. Wskazali, że znaczniki czasu przypisywane podczas odbioru mogą nie odpowiadać rzeczywistym chwilom akwizycji. Zaproponowana metoda wykorzystuje statystyczną estymację przesunięcia z użyciem mediany w przesuwającym się oknie. Praca stanowi bezpośrednie uzasadnienie oznaczania pomiarów czasem u źródła oraz ograniczania wpływu zmiennych opóźnień komunikacyjnych.

Li i Mourikis [4] rozpatrywali kalibrację przesunięcia czasowego w systemach wizyjno-inercyjnych. Zaproponowali estymację przesunięcia z wykorzystaniem rozszerzonego filtru Kalmana, prowadzoną równolegle z estymacją ruchu. Rozwiązanie wskazuje na znaczenie kompensowania różnic czasowych, jednak pełny model fuzji wizyjno-inercyjnej nie był niezbędny w zakresie niniejszego prototypu.

Sundararaman, Buy i Kshemkalyani [5] przedstawili przegląd metod synchronizacji zegarów w bezprzewodowych sieciach czujnikowych. Omówili między innymi przesunięcie zegarów, dryft, dokładność i koszty komunikacji. Publikacja pozwala rozdzielić problem ustalenia relacji między zegarami od późniejszego dopasowania poszczególnych pomiarów.

Dokument RFC 5905 [7] opisuje Network Time Protocol (NTP), w tym wymianę czterech znaczników czasu umożliwiających szacowanie opóźnienia i przesunięcia zegarów. Mechanizm ten wykorzystano jako podstawę własnego protokołu synchronizacyjnego w wydzielonej sieci lokalnej. Nie implementowano kompletnego protokołu NTP ani synchronizacji z internetowym serwerem czasu.

### 3.3. Akwizycja danych pomiarowych i obrazowych

Dokumentacja ESP-IDF [8] opisuje zasoby ESP32-C3, w tym obsługę komunikacji, przerwań i timerów. Z punktu widzenia projektu istotna jest możliwość uzyskiwania znaczników czasu o wysokiej rozdzielczości niezależnie od chwili wysłania danych.

Specyfikacja MPU-6000/MPU-6050 [9] zawiera informacje o trójosiowym akcelerometrze i żyroskopie, zakresach pomiarowych oraz komunikacji I²C. Pozwala określić sposób akwizycji danych, z uwzględnieniem różnicy pomiędzy chwilą udostępnienia próbki przez czujnik a jej późniejszym odczytem. Zastosowany moduł wykazuje różnicę w identyfikatorze układu względem oryginalnego MPU-6050, dlatego zgodność oceniano eksperymentalnie.

Podręcznik biblioteki Picamera2 [10] opisuje programową konfigurację kamery oraz metadane klatek, w szczególności `SensorTimestamp`. Dane te umożliwiają określanie czasu klatek na podstawie informacji z toru rejestracji obrazu, a nie chwili ich odebrania przez aplikację. W analizie należy dodatkowo uwzględnić ekspozycję i sekwencyjny odczyt wierszy sensora.

### 3.4. Elektronika i architektura systemów wbudowanych

Horowitz i Hill [11] przedstawiają zasady projektowania układów elektronicznych, zasilania oraz łączenia obwodów analogowych i cyfrowych. W projekcie literatura ta stanowi podstawę do rozpatrywania separacji obwodów i zgodności poziomów logicznych. Platt [12] uzupełnia te zagadnienia o praktyczne techniki montażu, lutowania i wykonywania trwałych połączeń elektrycznych.

Wolf [13] omawia projektowanie systemów wbudowanych, organizację zadań i współpracę sprzętu z oprogramowaniem. Zasady te wykorzystano przy rozdzielaniu akwizycji, transmisji oraz przetwarzania danych pomiędzy urządzenia. Liu [14] przedstawia podstawy systemów czasu rzeczywistego, w tym planowanie zadań okresowych i sporadycznych oraz analizę opóźnień i jitteru. W projekcie szczególne znaczenie ma uniezależnienie akwizycji od zmiennego czasu obsługi komunikacji.

### 3.5. Wnioski z przeglądu literatury

Za najbardziej odpowiednie podejście dla prototypu uznano wykorzystanie lokalnych zegarów monotonicznych, znaczników nadawanych u źródła, okresowej wymiany komunikatów synchronizacyjnych oraz estymacji przesunięcia i dryftu zegarów. W zakresie komunikacji przyjęto lekką transmisję UDP dla pomiarów i synchronizacji oraz osobny kanał do przesyłania obrazu.

Wybrane podejście jest prostsze od pełnej fuzji wizyjno-inercyjnej, a jednocześnie pozwala stworzyć podstawę do jej późniejszego zastosowania. Jego skuteczność wymaga oceny na podstawie pomiarów, z rozróżnieniem zgodności modelu zegara, opóźnień transmisji i rzeczywistej dokładności czasowej powiązania zdarzeń.

## 4. Założenia projektowe

### 4.1. Wymagania funkcjonalne i techniczne

Na podstawie specyfikacji systemu przyjęto wymagania przedstawione w tabeli 1. Wymagania dotyczą warstwy komunikacyjnej i synchronizacyjnej, a nie końcowej oceny wyniku treningu.

**Tabela 1. Podstawowe wymagania projektowe.**

| ID | Wymaganie |
|---|---|
| W1 | Nadawanie znaczników czasu próbkom IMU, zdarzeniom spustu i klatkom obrazu u źródła. |
| W2 | Dopasowywanie zdarzenia spustu do klatki z docelową dokładnością do 5 ms i maksymalnym błędem 10 ms. |
| W3 | Odbieranie i łączenie strumieni danych na laptopie w czasie rzeczywistym. |
| W4 | Brak utraty zdarzeń spustu; wykrywalność ewentualnych strat próbek i klatek. |
| W5 | Wykorzystanie wydzielonej sieci lokalnej, niewymagającej dostępu do Internetu. |

### 4.2. Architektura systemu

System podzielono na trzy urządzenia wykonujące odrębne zadania. ESP32 jest źródłem danych pomiarowych, Raspberry Pi odpowiada za akwizycję obrazu i referencyjną podstawę czasu, a laptop odbiera, synchronizuje, koreluje i archiwizuje dane. Urządzenia komunikują się za pośrednictwem routera.

![Architektura systemu](rysunki_sprawozdania/architektura.png)

*Rysunek 1. Architektura systemu i kierunki przepływu danych. Źródło: opracowanie własne na podstawie specyfikacji projektu.*

Bezprzewodowe połączenie ESP32 pozwala zachować mobilność modułu pomiarowego. Do przesyłania obrazu wykorzystano połączenie przewodowe o przepustowości 1 Gbit/s. Zastosowanie oddzielnych kanałów komunikacji pozwala obsługiwać dane o różnych rozmiarach i częstotliwościach generowania.

**Tabela 2. Kanały komunikacyjne systemu.**

| Połączenie | Transport | Dane |
|---|---|---|
| ESP32 – laptop | UDP | Próbki IMU, zdarzenia spustu, raporty synchronizacyjne i diagnostyka. |
| ESP32 – Raspberry Pi | UDP | Wymiana komunikatów synchronizacji czasu. |
| Raspberry Pi – laptop | ZeroMQ PUSH/PULL na TCP | Klatki obrazu i metadane czasowe. |

### 4.3. Założenia czasowe

Częstotliwość rejestracji obrazu przyjęto na poziomie około 120 klatek/s, co odpowiada okresowi około 8,33 ms. Przy regularnie dostępnych klatkach i idealnie zgodnych znacznikach czasu wybór najbliższej klatki powoduje niepewność kwantyzacji wynoszącą około ±4,17 ms. Przy 30 klatkach/s niepewność ta wynosiłaby około ±16,67 ms, przekraczając przyjęte wymaganie.

Poza kwantyzacją należy uwzględnić błąd synchronizacji zegarów (cel do 1 ms), różnice w czasie ekspozycji poszczególnych wierszy sensora, opóźnienie toru pomiarowego oraz niepewność przypisania czasu zdarzenia spustu. Wartość ±4,17 ms nie jest zatem gwarancją dokładności całego systemu, lecz jedną ze składowych budżetu błędu czasowego.

## 5. Realizacja części sprzętowej

### 5.1. Moduł pomiarowo-komunikacyjny

Moduł pomiarowo-komunikacyjny wykonano z wykorzystaniem płytki DFRobot Beetle ESP32-C3 V2.0.0, jednostki inercyjnej sprzedawanej jako MPU-6050 oraz optoizolatora PC817. Mikrokontroler pozyskuje dane o ruchu repliki i sygnał elektryczny związany z aktywacją spustu. Wskaźnik laserowy stanowi niezależny element wyposażenia i nie jest sterowany przez ESP32.

Moduł IMU udostępnia pomiary przyspieszenia i prędkości kątowej w trzech osiach. Komunikuje się z mikrokontrolerem poprzez magistralę I²C oraz dodatkowy sygnał gotowości próbki. W części związanej z odczytem spustu wykorzystano optoizolator, którego zadaniem jest separacja obwodu repliki od elektroniki pomiarowej. Obwody posiadają oddzielne źródła zasilania.

![Schemat modułu pomiarowo-komunikacyjnego](rysunki_sprawozdania/schemat_modulu.png)

*Rysunek 2. Schemat modułu pomiarowo-komunikacyjnego. Źródło: dokumentacja projektowa, KiCad, 18.10.2026 (rysunek wyeksportowany z oryginalnego PDF).* 

### 5.2. Moduł wizyjny i pozostałe wyposażenie

Moduł wizyjny zrealizowano na Raspberry Pi 4 Model B z 8 GB pamięci RAM, wyposażonym w Camera Module 3 z sensorem IMX708. Kamera współpracuje z komputerem jednopłytkowym poprzez interfejs CSI. Do odbioru danych wykorzystano komputer centralny z systemem Windows, a do zestawienia połączeń sieciowych — router obsługujący Wi-Fi 2,4 GHz i gigabitowy Ethernet.

**Tabela 3. Główne elementy stanowiska pomiarowego.**

| Element | Model lub charakterystyka | Funkcja |
|---|---|---|
| Mikrokontroler | DFRobot Beetle ESP32-C3 V2.0.0 | Akwizycja i transmisja danych pomiarowych. |
| Jednostka inercyjna | Moduł sprzedawany jako MPU-6050 | Pomiar ruchu w sześciu osiach. |
| Optoizolator | PC817 | Interfejs sygnału elektrycznego spustu. |
| Zasilanie modułu | Li-Po 3,7 V, 300 mAh (według schematu) | Zasilanie elektroniki pomiarowej. |
| Zasilanie repliki | Li-Po 7,4 V | Zasilanie repliki. |
| Wskaźnik laserowy | Niezależny moduł | Punkt obserwowany przez kamerę. |
| Komputer jednopłytkowy | Raspberry Pi 4B, 8 GB | Akwizycja obrazu i zegar referencyjny. |
| Kamera | Raspberry Pi Camera Module 3, IMX708 | Rejestracja obrazu tarczy. |
| Router i laptop | Wi-Fi 2,4 GHz, Ethernet 1 Gbit/s | Komunikacja i integracja danych. |

### 5.3. Uwagi dotyczące dokumentacji sprzętowej

Schemat na rysunku 2 przedstawia dokumentację z października 2026 r., a specyfikacja miała charakter roboczy. Pomiędzy źródłami występują różnice: schemat podaje pojemność akumulatora repliki 600 mAh, specyfikacja — 1600 mAh. Schemat pokazuje również zasilanie IMU z obwodu akumulatora modułu, podczas gdy specyfikacja wskazuje 3,3 V; README ESP32 odnotowuje pomiar około 4 V na zasilaniu konkretnej płytki IMU. Dokumentacja nie pozwala jednoznacznie ustalić końcowej konfiguracji zasilania i zgodności parametrów elektrycznych wszystkich elementów. Przed zamknięciem dokumentacji sprzętowej należy potwierdzić stan rzeczywistego układu i zaktualizować schemat oraz zestawienie elementów. Nie zmieniano oryginalnego rysunku.

## 6. Realizacja części programistycznej

Oprogramowanie podzielono zgodnie z architekturą sprzętową. Kod mikrokontrolera napisano w C++ z wykorzystaniem frameworka Arduino i środowiska PlatformIO. Aplikacje Raspberry Pi i laptopa przygotowano w języku Python. Podział na niezależne moduły umożliwia testowanie poszczególnych elementów bez uruchamiania całego stanowiska.

### 6.1. Oprogramowanie ESP32

Firmware realizuje akwizycję pomiarów IMU, rejestrację zdarzeń spustu, wymianę synchronizacyjną z Raspberry Pi oraz przesyłanie danych na laptop. Próbki IMU pozyskiwane są z nominalną częstotliwością 100 Hz, na podstawie sygnału `DATA_RDY`. Przerwanie zapisuje lokalny znacznik czasu, natomiast właściwy odczyt rejestrów czujnika wykonywany jest poza procedurą obsługi przerwania. Przesyłane są surowe wartości z sześciu osi.

Sygnał spustu jest przetwarzany na osobne zdarzenia z identyfikatorem i znacznikiem czasu. Oprogramowanie uwzględnia występowanie wielokrotnych zmian stanu wejścia podczas pojedynczej aktywacji. Zdarzenie opisuje elektryczny sygnał spustu, nie niezależnie zmierzoną chwilę opuszczenia lufy przez kulkę.

Komunikacja z laptopem wykorzystuje pakiety UDP. Oprócz danych pomiarowych przesyłane są raporty synchronizacyjne i statusy urządzenia. Numery sekwencyjne pakietów oraz liczniki diagnostyczne umożliwiają wykrywanie nieciągłości. Firmware obsługuje ponowne nawiązywanie łączności Wi-Fi.

### 6.2. Oprogramowanie Raspberry Pi

Oprogramowanie Raspberry Pi obejmuje dwa główne moduły: responder synchronizacji czasu (`sync_responder.py`) i nadajnik obrazu (`video_sender.py`). Pierwszy odpowiada na komunikaty synchronizacyjne ESP32, posługując się zegarem monotonicznym urządzenia. Drugi odpowiada za konfigurację kamery, akwizycję klatek i ich przesyłanie do komputera centralnego.

Kamera pracuje w trybie sensora 1536 × 864 przy około 120 klatkach/s. Do laptopa wysyłany jest nieskompresowany obraz monochromatyczny Y8 o rozdzielczości 640 × 360 wraz z metadanymi. Wykorzystano bibliotekę Picamera2 i mechanizm ZeroMQ PUSH/PULL. Akwizycję oddzielono od transmisji za pomocą ograniczonej kolejki, aby przeciążenie odbiorcy nie prowadziło do niekontrolowanego gromadzenia klatek. Obie aplikacje przygotowano do uruchamiania jako usługi systemowe `systemd`.

### 6.3. Oprogramowanie laptopa

Laptop stanowi centralny element integrujący system. Oprogramowanie odbiera i waliduje pakiety UDP oraz wiadomości wideo, estymuje relację pomiędzy zegarami, buforuje pomiary i dopasowuje zarejestrowane zdarzenia do danych obrazowych. Podstawowymi modułami są `receiver.py`, `clock_sync.py`, `video_stream.py`, `correlation.py` oraz `integrated_receiver.py`.

Opracowano również aplikację demonstracyjną `desktop_gui.py` wykorzystującą Tkinter. Interfejs prezentuje bieżący obraz, dwa ostatnie zdarzenia, informacje o synchronizacji oraz stan urządzeń. Udostępnia rozpoczęcie i zakończenie sesji, lokalny reset modelu zegara, diagnostykę, terminal danych, regulację jasności i kontrastu podglądu oraz eksport sesji. Znacznik testowy, dostępny jako funkcja symulowanego strzału, jest powiązany z aktualnie wyświetlaną klatką i zapisywany oddzielnie od rzeczywistych zdarzeń ESP32.

Aplikacja zapisuje pomiary i metadane w plikach CSV oraz JSON. Zapis obejmuje między innymi próbki IMU, zdarzenia spustu, znaczniki klatek, raporty synchronizacyjne, wyniki korelacji i liczniki diagnostyczne. Zakończoną sesję można wyeksportować do archiwum ZIP. W obecnej wersji nie archiwizuje się pełnego strumienia pikseli; obrazy wyświetlane w GUI przechowywane są tymczasowo w pamięci.

**Tabela 4. Podział funkcjonalny oprogramowania.**

| Urządzenie | Główne elementy | Funkcja |
|---|---|---|
| ESP32 | `main.cpp` | Akwizycja, zdarzenia, synchronizacja, telemetria. |
| Raspberry Pi | `sync_responder.py`, `video_sender.py`, `camera_config.py` | Zegar referencyjny, kamera, transmisja klatek. |
| Laptop | `receiver.py`, `clock_sync.py`, `video_stream.py`, `correlation.py`, `integrated_receiver.py` | Odbiór, walidacja, model czasu, korelacja. |
| Laptop | `desktop_gui.py`, `gui_backend.py`, `session_logger.py`, `export_session.py` | Wizualizacja, diagnostyka, zapis i eksport sesji. |

## 7. Integracja i synchronizacja systemu

### 7.1. Wspólna podstawa czasowa

Każde urządzenie posiada niezależny zegar. Jako referencyjną domenę czasu przyjęto zegar monotoniczny Raspberry Pi, wykorzystywany przez responder oraz przy interpretacji znaczników klatek. ESP32 przekazuje lokalne znaczniki w mikrosekundach, natomiast metadane kamery wykorzystują nanosekundy. Przeliczenia jednostek oraz estymacja relacji pomiędzy zegarami odbywają się na laptopie.

Przyjęto model liniowy relacji zegarów, który uwzględnia zarówno przesunięcie, jak i różnicę ich tempa. Model jest okresowo aktualizowany na podstawie wymiany komunikatów typu NTP. Wykorzystuje filtrowanie pomiarów według czasu obiegu (RTT) oraz regresję liniową w przesuwającym się oknie. Wyniki o większym opóźnieniu są ograniczane w procesie estymacji. Stan `READY` oznacza dostępność modelu, a `WAITING` — brak wystarczających danych do jego wyznaczenia.

Czas zegara laptopa służy do obsługi aplikacji i diagnostyki, ale nie jest automatycznie utożsamiany z czasem referencyjnym Raspberry Pi. Po wykryciu restartu ESP32 model czasu jest zerowany, ponieważ zmienia się epoka lokalnego zegara mikrokontrolera.

### 7.2. Korelacja danych

Przeliczone znaczniki czasu umożliwiają uporządkowanie danych pochodzących z różnych strumieni. Algorytm korelacji wykorzystuje buforowanie metadanych i odracza decyzję o przypisaniu klatki do zdarzenia do momentu, w którym dostępne są odpowiednie dane obrazowe. Uwzględnia przybliżony czas środka ekspozycji klatki. Wynik zawiera identyfikatory zdarzenia i klatki, różnicę ich znaczników czasu oraz informacje o najbliższej próbce IMU.

Aktualna implementacja nie wyznacza położenia plamki lasera w obrazie. W obliczeniach przyjęto środkowy wiersz obrazu i zerową stałą kalibracyjną toru. Konieczna jest zatem późniejsza walidacja odniesienia czasowego do rzeczywistego zdarzenia. W przypadku braku poprawnego modelu zegara lub odpowiednich danych wideo system raportuje brak dopasowania zamiast przypisywać wynik bez odpowiedniej podstawy.

## 8. Napotkane problemy i ich rozwiązania

Podczas realizacji projektu występowały problemy związane ze zgodnością sprzętu, właściwościami sygnałów i zmiennością transmisji. Najważniejsze problemy zestawiono w tabeli 5.

**Tabela 5. Problemy napotkane podczas realizacji i zastosowane rozwiązania.**

| Problem | Rozwiązanie lub stan prac |
|---|---|
| Brak poprawnej inicjalizacji IMU w bibliotece Adafruit. | Moduł zwracał `WHO_AM_I = 0x72` zamiast oczekiwanego `0x68`. Początkowo zastosowano obejście diagnostyczne w bibliotece, a następnie bezpośrednią obsługę rejestrów z wykorzystaniem `Wire.h`. |
| Wielokrotne impulsy sygnału spustu podczas jednej aktywacji. | Zastosowano programową eliminację wielokrotnych zdarzeń oraz identyfikację zdarzeń. Implementację dostosowano do polaryzacji zaobserwowanej na stanowisku, innej niż pierwotnie przewidziana w specyfikacji. |
| Możliwość pominięcia próbek podczas akwizycji. | Rozdzielono obsługę przerwań od odczytu danych i wykorzystano kolejkę oraz liczniki diagnostyczne. Nie wyeliminowano wszystkich pominięć; wymagają one dalszej kontroli. |
| Okresowe przerwy związane z pracą bez Serial Monitora. | W aktualnym kodzie ograniczono blokowanie programu przez diagnostykę USB (`Serial.setTxTimeoutMs(0)`). W dokumentacji laptopa problem jest jeszcze odnotowany jako ograniczenie; nie ma osobnego raportu potwierdzającego jego pełne usunięcie. |
| Zmienność opóźnień Wi-Fi. | Zastosowano filtrację raportów synchronizacyjnych według RTT, model dryftu zegara i wyłączenie oszczędzania energii radia po połączeniu. |
| Niestabilne czasy akwizycji kamery przy dynamicznym taktowaniu CPU. | Na Raspberry Pi zastosowano governor `performance`; pomiary wykazały poprawę stabilności pracy kamery. |
| Duża ilość danych obrazowych i ryzyko narastania opóźnień. | Wykorzystano obraz Y8, Ethernet 1 Gbit/s, rozdzielenie akwizycji i transmisji oraz ograniczone kolejki. |
| Brak dostępu do Internetu przez sieć pomiarową. | Oprogramowanie wdrażano lokalnie, a potrzebny pakiet pyzmq dostarczono w postaci pliku instalacyjnego. |
| Ciemny obraz podglądu przy stałej, krótkiej ekspozycji. | W GUI dodano regulację jasności i kontrastu wyświetlanej kopii obrazu, bez zmiany metadanych i danych źródłowych. |
| Utrata aktualności modelu po restarcie ESP32 lub zaniku raportów. | Wprowadzono wykrywanie zmiany epoki, reset i wygaszanie modelu; pomiary bez gotowego modelu pozostają oznaczone jako niezsynchronizowane. |

Rozwiązania te pozwoliły uzyskać działający prototyp, ale nie wszystkie mechanizmy odpornościowe zostały zweryfikowane w kontrolowanych warunkach awaryjnych. W szczególności powielanie komunikatów o zdarzeniach nie jest równoważne gwarantowanej transmisji podczas całkowitej utraty łączności.

## 9. Testy i osiągnięte rezultaty

Weryfikacja obejmowała testy poszczególnych urządzeń, pomiary transmisji i synchronizacji, a następnie sesje zintegrowanego systemu. Wyniki przedstawiono na podstawie raportów zachowanych w repozytorium i danych CSV/JSON z sesji pomiarowych. Nie traktowano przykładowych komunikatów diagnostycznych ani scenariuszy przyszłych testów jako wyników wykonanych pomiarów.

### 9.1. Testy modułu ESP32

W testach z 22.11.2026 uzyskano częstotliwość około 100–101 próbek IMU na sekundę, z odstępem pomiędzy próbkami około 9985 µs. W opisanym teście akwizycji nie wystąpiły błędy I²C ani nowe pominięcia przerwań. Podczas testu transmisji UDP odbierano około 21–22 pakiety/s; w pokazanych logach nie stwierdzono braków numerów sekwencyjnych i błędów dekodowania. W osobnej serii odebrano 5/5 zdarzeń spustu wraz z ich powtórzeniami, które poprawnie rozpoznano jako duplikaty.

W dokumentacji odnotowano także licznik `imuSkipped` równy 4, który w czasie dalszych obserwacji nie wzrastał. Brak luk w pakietach sieciowych nie dowodzi braku pominięć próbek przed ich wysłaniem.

### 9.2. Testy Raspberry Pi i transmisji obrazu

Pierwsze testy kamery przeprowadzono 18.10.2026 bez przesyłania obrazu przez sieć. Następnie 23.11.2026 zweryfikowano pracę kompletnego nadajnika ZeroMQ, w tym wykonano 10-minutowy pomiar transmisji do komputera połączonego przez Ethernet. Zestawienie wyników przedstawia tabela 6.

**Tabela 6. Wyniki akwizycji i transmisji obrazu.**

| Parametr | Akwizycja, 60 s | Akwizycja, 300 s | Transmisja Ethernet, 600 s (T4) |
|---|---:|---:|---:|
| Liczba klatek | 7 208 | 36 034 | 72 077 |
| Częstotliwość [fps] | 120,13 | 120,11 | 120,12 |
| Brakujące klatki | 0 | 0 | 0 |
| Opóźnienie przechwycenia, mediana [ms] | 14,1 | 14,1 | 15,5 |
| Obciążenie CPU, cały system | 8,6% | 8,6% | ok. 15% |
| Temperatura | 43,8°C (koniec) | 50,1°C (koniec) | 57–61°C |
| Przepustowość strumienia [Mbit/s] | — | — | 221,5 |
| Ograniczanie wydajności (throttling) | Nie | Nie | Nie |

Test T4 spełnił wymagania specyfikacji dotyczące częstotliwości 120 fps ±1% oraz braku throttlingu. W trakcie odbioru po Ethernet nie stwierdzono brakujących ani niepoprawnych klatek. Pomiar wykonano z komputerem stacjonarnym deweloperskim, nie z docelowym laptopem. Opóźnienie przechwycenia obrazu jest miarą czasu dostarczenia gotowej klatki, a nie błędu synchronizacji jej znacznika.

### 9.3. Testy komunikacji synchronizacyjnej

Przed integracją ESP32 przetestowano responder Raspberry Pi z klientem testowym. W pomiarach z 23.11.2026 wykonano próby lokalne oraz przez sieć Wi-Fi i Ethernet.

**Tabela 7. Wyniki testów respondera synchronizacji czasu.**

| Połączenie | Odebrane / wysłane | RTT mediana [ms] | RTT P95 [ms] | RTT max [ms] |
|---|---:|---:|---:|---:|
| Loopback na Raspberry Pi | 1000/1000 | 0,054 | 0,060 | 0,251 |
| Laptop przez Wi-Fi – RPi | 298/300 | 5,1 | 15,7 | 64,5 |
| PC przez Ethernet – RPi | 300/300 | 0,39 | 0,47 | 0,98 |

Czas obsługi komunikatu po stronie Raspberry Pi wynosił typowo kilka mikrosekund. Zasadniczą część opóźnienia w konfiguracji Wi-Fi stanowił tor komunikacyjny. Powyższe wyniki dotyczą klienta testowego, natomiast pomiar rzeczywistego połączenia ESP32–RPi przedstawiono w kolejnym podrozdziale.

### 9.4. Benchmark stabilności modelu zegara

Przeprowadzono pomiar synchronizacji ESP32–RPi trwający 3556,5 s (około 59 min i 17 s), obejmujący 3554 raporty synchronizacyjne. Analizę wykonano na podstawie czterech znaczników czasu zapisanych w raportach. Oceniono RTT, dryft zegarów, reszty regresji oraz reszty predykcji typu walk-forward, w której model wyznaczony wcześniej przewiduje czas kolejnego raportu bez wykorzystania tego raportu do dopasowania.

**Tabela 8. Wyniki benchmarku synchronizacji ESP32–RPi.**

| Parametr | Wynik |
|---|---:|
| Czas pomiaru [s] | 3556,5 |
| Liczba raportów | 3554 |
| Raporty ze stanem READY | 3428 (96,45%) |
| Najdłuższy odstęp między raportami [s] | 1,060 |
| RTT: mediana / P95 / max [ms] | 4,233 / 13,602 / 121,511 |
| Dryft: mediana / min / max [ppm] | 12,366 / 1,992 / 19,198 |
| Mediana RMS reszt regresji [µs] | 138,994 |
| Liczba predykcji walk-forward | 3427 |
| Mediana bezwzględnej reszty predykcji [µs] | 219,409 |
| P95 bezwzględnej reszty predykcji [ms] | 3,211 |
| Maksymalna bezwzględna reszta predykcji [ms] | 50,294 |
| P95 reszt predykcji dla raportów wybranych filtrem RTT [µs] | 388,501 |

![Przebieg RTT](rysunki_sprawozdania/benchmark_rtt.png)

*Rysunek 3. Przebieg czasu obiegu komunikatów synchronizacyjnych RTT. Źródło: wyniki benchmarku synchronizacji, `session_001_rtt.png`.*

![Przebieg dryftu](rysunki_sprawozdania/benchmark_dryft.png)

*Rysunek 4. Przebieg estymowanego dryftu zegarów. Źródło: wyniki benchmarku synchronizacji, `session_001_drift.png`.*

![Reszty predykcji](rysunki_sprawozdania/benchmark_predykcja.png)

*Rysunek 5. Reszty predykcji walk-forward modelu synchronizacji. Źródło: wyniki benchmarku synchronizacji, `session_001_prediction.png`.*

W czasie pomiaru nie odnotowano przerw pomiędzy raportami dłuższych niż 2 s. Nie oznacza to jednak ciągłej dostępności gotowego modelu: stan READY występował w 96,45% raportów. Typowe reszty modelu były małe, jednak duże opóźnienia sieciowe wiązały się z występowaniem wartości skrajnych.

RMS regresji określa dopasowanie modelu do danych użytych w estymacji, a reszty predykcji odnoszą się do kolejnych raportów sieciowych. Żadna z tych miar nie jest niezależnym pomiarem bezwzględnego błędu synchronizacji. W szczególności wpływ asymetrii opóźnień pozostaje nieznany. Nie można zatem na tej podstawie potwierdzić wymaganej dokładności zegarów do 1 ms.

### 9.5. Porównanie wariantów filtracji RTT

Na tym samym zbiorze raportów porównano offline trzy warianty progu względem minimalnego RTT w oknie. Każdy wariant oceniono z wykorzystaniem identycznego zbioru wspólnych predykcji walk-forward. Wyniki porównania przedstawiono w tabeli 9.

**Tabela 9. Porównanie wariantów filtru RTT na tych samych danych.**

| Próg względem RTT min. | READY [% raportów] | Mediana RMS [µs] | P95 reszty predykcji [µs] | P95 dla 25% raportów z najniższym RTT [µs] |
|---|---:|---:|---:|---:|
| +1 ms | 96,45 | 139,0 | 3210,6 | 139,2 |
| +1,5 ms | 97,36 | 216,5 | 3234,4 | 162,5 |
| +2 ms | 97,50 | 267,6 | 3236,2 | 191,5 |

![Porównanie dostępności modelu](rysunki_sprawozdania/porownanie_ready.png)

*Rysunek 6. Dostępność modelu synchronizacji dla porównywanych wariantów filtru RTT. Źródło: analiza offline, `session_001_rtt_ready.png`.*

Zwiększenie progu poprawiało dostępność modelu, lecz podnosiło medianę RMS i nieznacznie pogarszało reszty predykcji. W kodzie zachowano wariant +1 ms. Wynik wskazuje na kompromis między dostępnością modelu a jakością jego dopasowania. Pomiary wybranego podzbioru o niskim RTT nie powinny być interpretowane jako dokładność osiągana w całym czasie pracy systemu.

### 9.6. Testy zintegrowanego systemu i rejestracji sesji

Analizie poddano cztery zapisane sesje z 28–29.11.2026. Łącznie obejmowały 373,1 s rejestracji, 37 330 próbek IMU, 44 779 zaakceptowanych klatek oraz 21 unikatowych zdarzeń spustu. W każdej sesji liczba poprawnych dopasowań była równa liczbie zarejestrowanych zdarzeń.

**Tabela 10. Wyniki czterech sesji zintegrowanego systemu.**

| Początek sesji (czas lokalny) | Czas [s] | Próbki IMU | Klatki | Zdarzenia / MATCH | Mediana \|Δt\| [ms] | Max \|Δt\| [ms] |
|---|---:|---:|---:|---:|---:|---:|
| 28.11, 23:30:04 | 129,075 | 12 915 | 15 492 | 3/3 | 1,976 | 2,907 |
| 28.11, 23:37:09 | 55,339 | 5 530 | 6 637 | 5/5 | 1,121 | 3,589 |
| 28.11, 23:55:43 | 97,190 | 9 720 | 11 657 | 5/5 | 1,694 | 3,420 |
| 29.11, 00:15:40 | 91,496 | 9 165 | 10 993 | 8/8 | 1,466 | 3,677 |
| **Łącznie** | **373,100** | **37 330** | **44 779** | **21/21** | **1,694** | **3,677** |

Źródło: obliczenia na podstawie plików `summary.json` i `matches.csv` z czterech katalogów `laptop/sessions/`. Δt oznacza różnicę pomiędzy czasem referencyjnym wybranej klatki a przeliczonym czasem zdarzenia; wartości bezwzględne pochodzą z kolumny `abs_delta_ms`.

Średnia bezwzględna różnica czasowa wyniosła 1,820 ms, mediana 1,694 ms, a największa wartość 3,677 ms. We wszystkich 21 przypadkach obliczona różnica była mniejsza niż 5 ms. Wynik potwierdza działanie mechanizmu korelacji w zarejestrowanych sesjach, nie jest jednak niezależnym potwierdzeniem fizycznej dokładności dopasowania do klatki. W szczególności dobór klatki odbywa się na podstawie tego samego modelu czasu, którego dokładność wymaga odrębnej walidacji.

W podsumowaniach wszystkich czterech sesji nie odnotowano luk numeracji UDP, luk numeracji klatek ani przepełnień kolejki wideo. Nie wystąpiły również błędy zapisu sesji (`writer_error=null`) ani utracone wiersze rejestratora (`dropped_rows=0`). Odczytane liczniki pominięć IMU miały wartości 4 lub 5 i nie wzrastały w obrębie poszczególnych sesji. Nie potwierdzają one całkowitego braku pominięć przed rozpoczęciem sesji.

Ostatnia sesja zawiera wpisy rozpoczęcia i zakończenia rejestracji przez GUI oraz dwa znaczniki `GUI` w pliku `markers.csv`, zapisane niezależnie od ośmiu zdarzeń spustu. Stanowi to potwierdzenie rozdzielenia zdarzeń pomiarowych od znaczników testowych w mechanizmie archiwizacji.

### 9.7. Ocena realizacji wymagań i planu testów

**Tabela 11. Ocena realizacji wymagań na podstawie dostępnych wyników.**

| Wymaganie | Ocena |
|---|---|
| W1 — znaczniki czasu u źródła | Zrealizowane w zakresie prototypu; rzeczywiste opóźnienia fizyczne torów pomiarowych wymagają dalszej walidacji. |
| W2 — dokładność dopasowania | W 21 przypadkach obliczona różnica była mniejsza niż 5 ms. Bezwzględna dokładność fizyczna nie została potwierdzona. |
| W3 — integracja w czasie rzeczywistym | Potwierdzona funkcjonalnie przez jednoczesny odbiór i dopasowanie strumieni; nie wyznaczono pełnego opóźnienia od akwizycji do prezentacji. |
| W4 — niezawodność | Brak wykrytych strat komunikacyjnych w czterech sesjach; brak gwarancji dostarczenia każdego zdarzenia podczas awarii sieci. |
| W5 — wydzielona sieć | Zrealizowano komunikację przez dedykowany router bez konieczności dostępu do Internetu. Nie udokumentowano pełnej izolacji wszystkich dodatkowych interfejsów urządzeń. |

W specyfikacji przewidziano pięć głównych testów (T1–T5). Na podstawie zachowanych raportów można potwierdzić spełnienie kryteriów T4 — wydajności Raspberry Pi. Badania komunikacji i sesji zintegrowanych dostarczają częściowej weryfikacji T3, lecz nie obejmują pełnej przewidzianej serii warunków sieciowych. Benchmark około 59 minut stanowi ocenę stabilności modelu czasu, a nie kompletną realizację T5 z kontrolowanym restartem, przerwą sieciową i pomiarem resynchronizacji. Nie odnaleziono wyników niezależnych testów referencyjnych T1 (dokładność zegarów) oraz T2 (rzeczywista dokładność dopasowania do obrazu).

Dokumentacja Raspberry Pi odnotowuje poprawne przejście 21 testów jednostkowych oprogramowania respondera i wideo. Instrukcja GUI opisuje 27 testów jednostkowych i integracyjnych oraz uruchomienie okna na wirtualnym ekranie. Są to wyniki raportowane w dokumentacji projektu, odrębne od opisanych wyżej pomiarów sprzętowych.

## 10. Wnioski

Zrealizowany prototyp umożliwia jednoczesny odbiór danych inercyjnych, zdarzeń spustu oraz obrazu z kamery, przeliczenie ich do wspólnej domeny czasu i archiwizację wyników. Osiągnięto nominalne częstotliwości około 100 Hz dla IMU oraz około 120 fps dla kamery. Testy transmisji obrazu wykazały możliwość przesyłania nieskompresowanego strumienia Y8 przez sieć gigabitową bez wykrytych strat w trakcie 10-minutowego pomiaru.

Wyniki benchmarku potwierdzają przydatność okresowej wymiany komunikatów, filtracji RTT i modelu liniowego zegarów. Jednocześnie wskazują, że opóźnienia sieci bezprzewodowej mają istotny wpływ na dostępność i ocenę jakości modelu. Zwiększenie progu filtracji poprawiało dostępność synchronizacji kosztem wzrostu rozrzutu reszt. Nie można utożsamiać niskiej wartości RMS regresji z bezwzględną dokładnością synchronizacji.

W czterech sesjach zintegrowanego systemu wszystkie 21 zarejestrowanych zdarzeń uzyskało wynik korelacji. Maksymalna obliczona różnica znaczników czasu wyniosła 3,677 ms. Rezultat potwierdza poprawne funkcjonowanie mechanizmu w badanych sesjach, ale nie zastępuje niezależnego pomiaru fizycznej dokładności. Podstawowy cel funkcjonalny projektu został osiągnięty, natomiast pełna walidacja założeń ilościowych oraz odporności na awarie wymaga dalszych badań.

## 11. Podsumowanie i dalszy rozwój

W ramach projektu przejściowego przygotowano sprzętową i programową podstawę trenażera strzeleckiego. Wykonano moduł pomiarowo-komunikacyjny, skonfigurowano system wizyjny, opracowano warstwę transmisji i synchronizacji, zintegrowano dane na komputerze centralnym oraz przygotowano interfejs demonstracyjny i mechanizm rejestracji sesji. Uzyskany prototyp pozwala prowadzić dalsze prace bez konieczności ponownego projektowania podstawowej architektury komunikacyjnej.

Dalsze prace powinny objąć niezależną walidację synchronizacji i czasów toru pomiarowego, sprawdzenie odporności systemu na długotrwałą pracę i awarie komunikacji, kalibrację IMU, weryfikację dokumentacji zasilania i montażu oraz rozwój części wizyjnej. Dopiero po wykonaniu tych prac możliwa będzie pełniejsza ocena dokładności systemu i wykorzystanie zgromadzonych danych do analizy przebiegu treningu.

## Literatura

[1] A. Kirilov, D. Chikurtev, G. Nedeltcheva, P. So, **„Assessing MQTT, CoAP, and HTTP Performance in Real-Life Scenarios on ESP32-Based IoT Nodes”**, *Engineering Proceedings*, vol. 150, nr 1, art. 126, MDPI, 2026. https://doi.org/10.3390/engproc2026150126

[2] P. Levush, A. Luchechko, **„Performance Evaluation of ESP-NOW for Low-Latency Indoor IoT Systems”**, *Advances in Cyber-Physical Systems*, vol. 11, Lviv Polytechnic National University, 2026. https://doi.org/10.23939/acps2026.01.001

[3] F. Malawski, K. Kapela, M. Krupa, **„Synchronization of External Inertial Sensors and Built-in Camera on Mobile Devices”**, *2023 IEEE Symposium Series on Computational Intelligence (SSCI)*, IEEE, 2023. https://doi.org/10.1109/SSCI52147.2023.10371853

[4] M. Li, A. I. Mourikis, **„3-D Motion Estimation and Online Temporal Calibration for Camera-IMU Systems”**, *2013 IEEE International Conference on Robotics and Automation (ICRA)*, IEEE, 2013. https://doi.org/10.1109/ICRA.2013.6631398

[5] B. Sundararaman, U. Buy, A. D. Kshemkalyani, **„Clock Synchronization for Wireless Sensor Networks: A Survey”**, *Ad Hoc Networks*, vol. 3, nr 3, s. 281–323, Elsevier, 2005. https://doi.org/10.1016/j.adhoc.2005.01.002

[6] L. L. Peterson, B. S. Davie, **„Computer Networks: A Systems Approach”**, wyd. 6, Morgan Kaufmann / Elsevier, 2021. https://shop.elsevier.com/books/computer-networks/peterson/978-0-12-818200-0

[7] D. L. Mills, J. Martin, J. Burbank, W. Kasch, **„Network Time Protocol Version 4: Protocol and Algorithms Specification”**, RFC 5905, Internet Engineering Task Force (IETF), 2010. https://www.rfc-editor.org/rfc/rfc5905

[8] Espressif Systems, **„ESP-IDF Programming Guide — ESP32-C3”**, oficjalna dokumentacja techniczna, Espressif Systems, wydanie internetowe aktualizowane (dostęp: 4.11.2026). https://documentation.espressif.com/esp-idf/en/latest/esp32c3/index.html

[9] InvenSense, **„MPU-6000/MPU-6050 Product Specification”**, nr PS-MPU-6000A-00, rev. 3.4, InvenSense, 2013. https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-6000-Datasheet.pdf

[10] Raspberry Pi Ltd, **„The Picamera2 Library”**, oficjalny podręcznik biblioteki Picamera2, Raspberry Pi, wydanie internetowe aktualizowane (dostęp: 4.11.2026). https://datasheets.raspberrypi.com/camera/picamera2-manual.pdf

[11] P. Horowitz, W. Hill, **„The Art of Electronics”**, wyd. 3, Cambridge University Press, 2015. https://www.cambridgebookshop.co.uk/products/the-art-of-electronics

[12] C. Platt, **„Make: Electronics”**, wyd. 3, Make: Community / Maker Media, 2021. https://www.oreilly.com/library/view/make-electronics-3rd/9781680456868/

[13] M. Wolf, **„Computers as Components: Principles of Embedded Computing System Design”**, wyd. 4, Morgan Kaufmann / Elsevier, 2016. https://shop.elsevier.com/books/computers-as-components/wolf/978-0-12-805387-4

[14] J. W. S. Liu, **„Real-Time Systems”**, Prentice Hall, 2000. https://books.google.com/books?id=uRlOngEACAAJ

## Spis rysunków

1. Architektura systemu i kierunki przepływu danych.
2. Schemat modułu pomiarowo-komunikacyjnego.
3. Przebieg czasu obiegu komunikatów synchronizacyjnych RTT.
4. Przebieg estymowanego dryftu zegarów.
5. Reszty predykcji walk-forward modelu synchronizacji.
6. Dostępność modelu synchronizacji dla porównywanych wariantów filtru RTT.

## Spis tabel

1. Podstawowe wymagania projektowe.
2. Kanały komunikacyjne systemu.
3. Główne elementy stanowiska pomiarowego.
4. Podział funkcjonalny oprogramowania.
5. Problemy napotkane podczas realizacji i zastosowane rozwiązania.
6. Wyniki akwizycji i transmisji obrazu.
7. Wyniki testów respondera synchronizacji czasu.
8. Wyniki benchmarku synchronizacji ESP32–RPi.
9. Porównanie wariantów filtru RTT na tych samych danych.
10. Wyniki czterech sesji zintegrowanego systemu.
11. Ocena realizacji wymagań na podstawie dostępnych wyników.
