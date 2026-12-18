# Wodzik

Jedno słowo. Jeden ruch. Klawiatura ekranowa dla Windows 11, na której piszesz samą myszką: klikasz litery, przeciągasz po nich albo tylko zatrzymujesz kursor. Podpowiada po polsku i angielsku i nie łączy się z internetem.

![Wodzik: klawiatura z podpowiedziami i panelem skrótów](https://wodzik.app/zrzuty/mist-00-hero.png)

Strona: [wodzik.app](https://wodzik.app). Wodzik jest za darmo, możesz [postawić kawę](https://buycoffee.to/wodzik). Błędy zgłaszaj w Issues, a problemy z bezpieczeństwem na security@wodzik.app. Jak to działa w środku: [docs/JAK-TO-DZIALA.md](docs/JAK-TO-DZIALA.md).

## Uruchomienie

Instalator i wersja bez instalacji (ZIP): [Releases](https://github.com/AdzikG/wodzik/releases/latest), obok sumy SHA-256 (`SHA256SUMS.txt`) i lista składników (`.cdx.json`). Program nie ma jeszcze podpisu cyfrowego, więc Windows przy pierwszym uruchomieniu pokaże ostrzeżenie SmartScreen: „Więcej informacji” → „Uruchom mimo to”. Zasady podpisywania: [Code signing policy](https://wodzik.app/podpis.html).

Z kodu źródłowego, z Pythonem 3.14:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\pip install -e .
.\.venv\Scripts\pythonw -m wodzik
```

## Okno klawiatury

- **Pokaż albo schowaj:** `Ctrl+Alt+K` albo ikona w zasobniku. Inny skrót: Ustawienia → Ogólne. Ponowne uruchomienie programu wysuwa klawiaturę, która już działa.
- **Górny pasek:** podgląd wpisywanego tekstu, tryb nurka, tryb prywatny (kapelusz z okularami), `⋯` (menu), `_` (minimalizuje albo chowa do zasobnika) i `X` (chowa do zasobnika).
- **Menu `⋯`:** klawiatura (QWERTY, T9, `</>`), język, blokada rozmiaru, panel skrótów i „Wszystkie ustawienia”.
- **Rozmiar:** ciągnij róg okna (proporcje zostają) albo krawędź (rozciąga tylko trochę). Powrót: Ustawienia → Wygląd → „Domyślny rozmiar”.
- **Motyw:** przy pierwszym uruchomieniu Wodzik bierze Mist, gdy Windows ma tryb jasny, a Midnight przy ciemnym. Zmiana: Ustawienia → Wygląd.
- **Start z Windows i wysuwanie po kliknięciu w pole tekstowe:** Ustawienia → Ogólne.
- **Ikona w zasobniku, prawy przycisk:** ustawienia, tryb prywatny, tryb nurka, „Przywróć położenie okna” (np. po odłączeniu monitora), folder z dziennikiem, zakończenie.
- **Tryb nurka** (po instalacji wyłączony): gdy kursor zjedzie z klawiatury na 1,5 s, chowa się ona w małą ikonkę i odsłania tekst. Pokazana klikiem w pole albo skrótem, a nieużyta, czeka 4 s. Najechanie na ikonkę (0,5 s), klik w nią albo `Ctrl+Alt+K` przywraca klawiaturę w tym samym miejscu, z tym, co było wpisane. Ikonkę można przeciągnąć. Czasy, wielkość i miejsce: Ustawienia → Tryb nurka.

## Pisanie

| Chcesz | Zrób |
|---|---|
| Litera | kliknij klawisz |
| Całe słowo | przeciągnij po literach z wciśniętym lewym przyciskiem (swipe) |
| Polski znak | przytrzymaj klawisz, kliknij prawym albo Alt + klawisz |
| Cyfra | przytrzymaj literę z górnego rzędu (q = 1 … p = 0); przy `e` i `o` pojawia się okienko, cyfra jest domyślna, obok polska litera. Albo włącz układ pełny (Ustawienia → Pisanie → Układ pełny), jak klawiatura fizyczna: rząd `Esc 1 … 0 - =` i Backspace szeroki jak dolna część Entera nad literami, za `p` `[ {` i `] }`, Enter na dwa rzędy w kształcie odwróconego L, Tab nad Caps Lock, Shift z nazwą; Shift, przytrzymanie lub prawy klik daje `! @ # $ % ^ & * ( )`, a przytrzymanie `e` i `o` od razu `ę` i `ó`; pole liczbowe nie przełącza wtedy na `&123`, a jego górny rząd ma zamiast cyfr `§ • – — „ ” « » ¿ ¡`. Nie w T9 i w trybie programowania |
| Znak nad symbolem lub w rogu klawisza (`_ + : " < > !`) | Shift i klawisz (z Shiftem ten znak jest jaśniejszy), przytrzymanie albo prawy klik. Polskie litery w rogach liter można schować, a cyfry spod q–p zabrać (Ustawienia → Pisanie → Klawisze). Każdy klawisz ma najwyżej jeden taki znak; przy literach jak na fizycznej klawiaturze: `- _`, `= +`, za `l` `; :` i `' "`, za `m` `, <`, `. >`, `? /`, w układzie pełnym za `p` `[ {` i `] }`; dłuższe przytrzymanie `?` daje do wyboru `/ ! | \`; nawiasy, `@`, `+` i reszta są na `&123`, najczęstsze także pod przytrzymaniem `&123` |
| Cyfra albo pojedyncza litera w T9 | przytrzymaj pole: cyfra jest domyślna, obok litery pola do wyboru. Pole 1 to klawisz `.,?!`: klik daje kropkę, kolejne szybkie kliki zmieniają ją na `,` `?` `!` (jak litery w telefonie), prawy klik cyfrę 1, przytrzymanie `1 . , ? ! :` (domyślnie 1). 0 jest na spacji pod 8, jak w telefonie: prawy klik, przytrzymanie albo Alt |
| Podgląd podczas swipe'a | gdy zatrzymasz kursor, pasek pokazuje słowo, które wejdzie po puszczeniu przycisku, a obok dłuższe, które mogą z niego wyjść; wjedź kursorem na jedno z nich i puść, żeby je wpisać (Ustawienia → Pisanie → Podgląd słowa) |
| Podpowiedź | kliknij słowo w pasku nad klawiszami; pasek ma do 15 słów, przewija się kółkiem myszy, przeciągnięciem w bok albo strzałkami na jego końcach: kursor zatrzymany na strzałce przewija bez klikania, kliknięcie przesuwa o prawie całą szerokość |
| Słowo spoza słownika ze swipe'a | gdy żadne słowo ze słownika nie pasuje do ruchu, na końcu odczytów w pasku pojawiają się litery odczytane z samego ruchu (bez polskich znaków); wybrane trafia do Twojego słownika. Trafne mniej więcej co trzeci raz; przy słowie, którego słownik nie zna, prowadź swipe wyraźnie wolniej, a litery pojawią się także wtedy, gdy klawiatura jest pewna innego słowa; wyłączysz w Ustawienia → Podpowiedzi |
| Cofnąć autokorektę albo słowo ze swipe'a | Backspace zaraz po nim; po autokorekcie także przycisk `↶ słowo` na początku paska: przywraca wpisane słowo i dodaje je do słownika, więc nie będzie już poprawiane |
| Skrót (SLA, API, NIP) | napisz go wielkimi literami: autokorekta go nie zmienia, a pasek proponuje dodanie do słownika |
| Adres e-mail albo strony, nazwa pliku | pisz normalnie: w test@gmail.com, onet.pl, plik.txt nic nie jest poprawiane ani zmieniane na wielką literę; adres e-mail trafia do słownika i podpowiada się po pierwszych literach (od razu po `+ słowo`) |
| Przesunąć kursor, przewinąć stronę (Ster) | przytrzymaj gałkę za spacją (w T9 w miejscu Alt, Alt jest tam, gdzie był Win) i odsuń mysz; przy przewijaniu klawiatura robi się przezroczysta, a nad gałką krzyżyk (tekst) albo kółko ze strzałkami (przewijanie) pokazuje, co się rusza. Ruch idzie w jednym kierunku: drugi przejmuje dopiero wyraźnie większe wychylenie, powrót do środka zaczyna od nowa. W polu tekstowym w bok: znaki, dalej słowa, na końcu skok na początek albo koniec wiersza; w górę i w dół: wiersze, dalej strony; z Shiftem zaznacza; w arkuszu (Excel, Calc) chodzi po komórkach. Poza polem tekstowym przewija okno, w które ostatnio kliknięto, w każdą stronę, tym szybciej, im dalej. Kliknięcie gałki pokazuje dymek: co Ster robi w tym miejscu. Z autoklikiem zatrzymaj kursor na gałce, potem odsuń go; koniec: postój w środku albo odjazd daleko. Ustawienia → Pisanie → Ster: wyłączenie (spacja wraca do pełnej szerokości) oraz osobno szybkość w tekście i szybkość przewijania |
| Kropka na końcu zdania | dwie spacje zaraz po słowie dają `. ` i wielką literę dalej, jak w telefonie; po słowie ze swipe'a albo z paska wystarczy jedna spacja więcej (Ustawienia → Podpowiedzi → Dwie spacje to kropka; nie w trybie programowania, terminalu ani polu hasła) |
| Skrót z kropką (np., m.in., godz.) | następne słowo zostaje małą literą; po itd., itp. i r. zaczyna się zdanie, Shift to cofa |
| Częste symbole bez zmiany widoku | przytrzymaj `&123` albo naciśnij na nim prawy przycisk (bez czekania): `@ % & # + - = _ * /`; przytrzymaj klawisz ze znakiem w rogu (patrz wyżej) |
| Pisanie głosem | klawisz z mikrofonem otwiera pisanie głosem Windows (Win+H) i świeci, dopóki jego panel jest otwarty; każde kliknięcie to Win+H, więc kolejne włącza lub wyłącza słuchanie; panel zamyka jego X albo Esc. W polu hasła i w trybie prywatnym klawisz jest przygaszony i nie działa (Windows może wysyłać nagranie do rozpoznawania mowy w chmurze); włączenie trybu prywatnego zamyka otwarte pisanie głosem (Esc trafia też do programu), a w polu hasła pasek podpowiedzi prosi o zamknięcie panelu |
| Symbole, emotikony | `&123`, klawisz z buźką (świeci, gdy widać emotki; `:-)` przełącza na emotki tekstowe; który zestaw otwiera się po uruchomieniu, wybierasz w Ustawienia → Pisanie → Emotki); pasek nad nimi pokazuje przypięte i ostatnio użyte, prawy klik przypina lub odpina; po przejściu do innego pola tekstowego klawiatura sama wraca z symboli do liter; spacja po cyfrze też wraca do liter („2 kawy” bez przełączania; nie w polu liczbowym; Ustawienia → Pisanie → Litery po liczbie) |
| Pole tylko na liczby | klawiatura sama przechodzi na `&123` (cyfry w górnym rzędzie) i wraca do liter po wyjściu z pola; działa w polach, które Windows zna jako liczbowe (pola ze strzałkami, klasyczne pola na cyfry), oraz w polach, których nazwa mówi o liczbie (telefon, PESEL, NIP, kod SMS, kod pocztowy, BLIK, PIN, CVV, numer karty lub konta, kwota); jeśli w takim polu wybierzesz litery (`ABC`), zostają do przejścia do innego pola |
| Zaznaczenie w innym programie | po przeciągnięciu albo podwójnym kliknięciu: Kopiuj, Wytnij, Usuń (z ikonami), „( )” i „„ ”” (bierze tekst w nawias lub cudzysłów; jedna linia, nie w trybie kodu), „Aa” zmienia wielkość liter po kolei: ala ma kota → Ala ma kota → ALA MA KOTA → ala ma kota (zaznaczenie zostaje, więc można klikać dalej; te same warunki co nawias), a dla jednego słowa „+ słowo” (do słownika) albo „Zablokuj”; przy dłuższym tekście „+ 7 słów” dodaje naraz wszystkie jego słowa, których słowniki nie znają (lista w podpowiedzi przycisku); w pasku podpowiedzi albo w dymku nad zaznaczeniem (Ustawienia → Pisanie, można wyłączyć). W VS Code i Eksploratorze tylko Kopiuj i Wytnij, bo nie podają, co zaznaczono |
| Podgląd tekstu | górny pasek pokazuje bieżący fragment zdania (od ostatniego . , ? ! ; :) wpisywany przez klawiaturę, z ostatnim słowem w kolorze, aż do kliknięcia gdzie indziej: widać, czy swipe trafił, gdy klawiatura zasłania pole (Ustawienia → Wygląd; nie w polu hasła). Po kliknięciu gdzie indziej zostaje samo logo. Ołówek (w kolorze akcentu) za tekstem, od drugiego słowa, znaczy, że można go poprawić: kliknięcie tekstu albo ołówka pokazuje słowa, które pasek wyświetla (bez tekstu nie ma ołówka, a pasek tylko przesuwa okno): wybrane słowo można zamienić na jedną z propozycji, usunąć albo „Wpisz od nowa”: słowo znika, kursor zostaje w jego miejscu, piszesz albo przeciągasz nowe, a przycisk „Na koniec” w pasku podpowiedzi wraca na koniec tekstu. Klawiatura cofa kursor strzałkami i wraca na koniec, ale tylko gdy program pokazuje przez UI Automation dokładnie ten tekst, który wpisała; inaczej nic nie zmienia. Nie w polu hasła, terminalu, kodzie ani oknie administratora |
| Podgląd schowka | po skopiowaniu pasek pokazuje „Wklej: „początek…”” przez 30 sekund (następne kopiowanie liczy czas od nowa, pisanie go nie skraca, „×” obok chowa go od razu); przycisk wkleja sam tekst bez formatowania (w schowku zostaje wtedy czysty tekst). Skopiowany obraz daje „Wklej obraz”. Tekst z Chrome, VS Code i innych programów na Chromium jest oznaczony jak hasło, więc przycisk pokazuje samo „Wklej”, bez treści; skopiowany w programie wykluczonym (Bitwarden) nie daje przycisku |
| Emoji po polsku | wpisz słowo (serce, kot, brawo, piwo): pasek pokazuje pasujące emoji po trzech podpowiedziach, kliknięcie wstawia emoji w miejsce słowa |
| T9 | `⋯` na górnym pasku → `T9` (po instalacji ukryty: Ustawienia → Pisanie → Tryby); `QWERTY` w tym samym menu wraca |
| Cyfry, symbole, emotki w T9 | `&123` daje klawiaturę cyfr (`1 2 3 ,` / `4 5 6 .` / `7 8 9 0`, obok `#+=` i `+`); symbole i emotki są na stronach po 18, klawisz `1/3` po lewej przechodzi do następnej; okno nie zmienia szerokości |
| Pomyłki w T9 | pole obok, jedno kliknięcie za mało albo za dużo: właściwe słowo i tak jest w pasku, a często od razu w tekście. Gdy pola nie dają żadnego słowa, spacja wstawia najbliższe; Backspace zaraz po niej to cofa |
| T9 litera po literze | klawisz `abc` w siatce T9 (świeci, gdy włączony): trzy kliknięcia pola „abc" dają „c". Wpisana litera świeci na klawiszu (podkreślona, w kolorze akcentu), póki kolejne kliknięcie ją zmienia (1 s); potem kliknięcie dopisuje nową. W polu hasła T9 zawsze pisze litera po literze: pod kropkami nie widać, jakie słowo zgadłby słownik |

Spacja uzupełnia polskie znaki i wielkie litery w słowach spoza słownika (pozno → późno), a w słowach znanych polskie znaki, gdy wyraźnie wskazuje na nie poprzednie słowo (wiem, ze → wiem, że; Backspace zaraz po niej to cofa); słowa tylko podobnego do wpisanego nie wstawia sama. Swipe zaczęty na znaku obok litery (`,` `.` `;` `-` przy m, l, p) liczy się od najbliższej litery; klik na ten znak dalej go wpisuje. Po swipe'ie pasek pokazuje inne odczyty gestu: 3, gdy gest był wyraźny, 5, gdy mógł znaczyć różne słowa. Za kreską są propozycje następnego słowa; po wybraniu odczytu zostają już tylko one. Po kropce zdanie zaczyna się wielką literą. Spacja wstawiona po słowie ze swipe'a albo z paska znika, gdy zaraz po nim wpiszesz `/`, `)`, `]` albo `}` (test/); listę znaków zmienisz w Ustawienia → Podpowiedzi → Znaki bez spacji przed sobą. Po wklejeniu (przycisk „Wklej” w pasku, Ctrl+V z panelu albo z klawiatury) słowo ze swipe'a dostaje spację przed sobą, a pasek podpowiada następne słowo po wklejonym tekście. Wklejonego tekstu nie widać w podglądzie i Wodzik niczego się z niego nie uczy.

## Programowanie

Tryb wybierasz w menu `⋯` na górnym pasku (Klawiatura: `QWERTY · T9 · </>`, świeci bieżący): tekst na QWERTY, tekst na T9 albo programowanie (zawsze na QWERTY). W tym samym menu jest język: w tekście słownik (`PL`/`EN`/`PL+EN`), w kodzie język programowania (Python, JS/TS, Java, C#, C/C++, SQL, HTML/CSS, Shell). Nazwa języka jest też na spacji. T9 i tryb programowania są po instalacji wyłączone: włączysz je w Ustawienia → Pisanie → Tryby. Wyłączony tryb nie ma przycisku w menu, a gdy zostaje samo QWERTY, menu nie ma części „Klawiatura”. Słownik przy pierwszym uruchomieniu idzie za językiem Windows: polski dla polskiego, inaczej angielski.

| W trybie kodu | Jak |
|---|---|
| Symbole języka | rząd nad literami, jedno kliknięcie; klawiatura rośnie o ten rząd. Przytrzymanie daje operatory: `=` → `==` `!=` `<=` `>=` `+=`, `-` → `->`, `&` → `&&`, `(` → `()` (kursor w środku) |
| Podpowiedzi | słowa kluczowe, funkcje i Twoje nazwy z tego języka; bez autokorekty i wielkich liter; spacja tylko po słowach typu `return`, `import` |
| Klawisze | bez polskich liter, więc Alt + litera to zwykły skrót w IDE; na spacji nazwa języka |
| Nazwa z kilku słów | `a_b` (w miejscu emotek), potem słowa oddzielane spacją: get user name → `get_user_name`; druga spacja, symbol albo Enter kończą. Przytrzymaj `a_b`, żeby wybrać styl: `a_b`, `aB`, `Ab`, `A_B`, `a-b` |
| Komentarz, tekst w cudzysłowie | podpowiedzi po polsku i angielsku |
| Git | klawisz `Git` (w miejscu mikrofonu): panel pokazuje polecenia git; od razu wykonują się tylko te, które coś pokazują (`status`, `diff`, `log`, `fetch`, `branch`); `push`, `pull`, `add -A`, `amend`, `stash` i inne zmieniające repozytorium są tylko wpisywane i czekają na Twój Enter, a `commit -m` i `switch -c` na dopisanie |
| Makra | Fn jak w tekście (F1–F12, makra), ale z osobnym zestawem makr dla kodu (Ustawienia → Makra → Zestaw makr) |

## Modyfikatory i skróty

- Shift, Ctrl, Win, Alt, Fn: jedno kliknięcie działa na następny klawisz, podwójne albo przytrzymanie blokuje (Shift: Caps Lock, także gdy już świecił). Klawisz Caps w układzie pełnym pisze wielkie litery (także całe słowa ze swipe'a), a znaki zostawia bez zmian; tam dwuklik albo przytrzymanie Shift zapala Caps, a kolejny klik w Shift go gasi.
- Autoklik (Ustawienia → Dostępność): klawisz klika się sam, gdy kursor postoi na nim ustawiony czas (domyślnie 800 ms); postęp pokazuje dolna krawędź klawisza, która wypełnia się turkusem od lewej (w motywach Windows i kontrastowym: pasek na dole klawisza). Ten sam klawisz klika znowu po zjechaniu z niego (albo, do wyboru, litera, cyfra i spacja po dwa razy dłuższym postoju); Backspace, strzałki i Del powtarzają przy dalszym postoju, najwyżej 25 razy (Backspace: znaki albo całe słowa, do wyboru w „Backspace przy dalszym postoju”); skróty z panelu, makra, polecenia git i akcje na zaznaczonym tekście klikają się po dwa razy dłuższym postoju; klawiatura pokazana pod nieruchomym kursorem czeka, aż kursor się poruszy; drugi postój na Shift, Ctrl, Alt, Win lub Fn blokuje klawisz. Strzałka kursora na górnym pasku (obok `⋯`, zawsze na wierzchu, nie w menu) świeci, gdy autoklik działa; postój albo klik na niej go wstrzymuje i wznawia (reaguje także podczas pauzy). Postój na `⋯` otwiera menu, a postój na pozycji menu ją wybiera; postój na tekście podglądu (z ołówkiem) otwiera poprawianie słów, a postęp pokazuje linia pod tekstem. Zwykłe kliki i swipe działają dalej, gesty na spacji są wtedy wyłączone. Polskie litery: Alt; cyfry: rząd cyfr albo `&123`.
- Swipe zatrzymaniem (Dostępność, przy włączonym autokliku): postój na pierwszej literze zaczyna ślad (litera zapala się i świeci, dopóki ślad trwa), kursor prowadzisz po literach bez klikania, postój na ostatniej wpisuje słowo: po chwili bez ruchu cały ten klawisz wypełnia się półprzezroczystym kolorem, które kurczy się do środka, a mijane klawisze nie pokazują nic; krótkie zawahania nie przerywają śladu, postój bez ruchu wpisuje samą literę, wyjechanie poza klawiaturę anuluje.
- Ctrl i Win są przytrzymane w systemie, dopóki świecą: Ctrl + klik myszą w innym oknie działa.
- Przy włączonym Ctrl albo Win (także z Shift) klawisze liter pokazują, co robi skrót: Ctrl → C „Kopiuj”, V „Wklej”, Z „Cofnij”; Win → D „Pulpit”, V „Schowek”. Litera zostaje w rogu klawisza.
- Alt z klawiszem, który ma drugi znak, wpisuje ten znak; z pozostałymi to zwykły skrót (Alt+Tab).
- Backspace kasujący słowa (Ustawienia → Pisanie): kliknięcie kasuje jeden znak, także zaraz po swipe, przytrzymanie kasuje całe słowa po kolei, po czterech coraz szybciej. Domyślnie wyłączone: przytrzymanie powtarza kasowanie znaków, a kliknięcie zaraz po swipe cofa całe słowo.
- Shift + Enter to nowa linia w czatach, w których Enter wysyła wiadomość (Messenger, Teams, ChatGPT).
- Fn: pasek podpowiedzi pokazuje F1–F12, panel boczny listę makr (w trybie kodu jego własnych).
- Panel po prawej: skróty jako ikony; opis ze skrótem pojawia się w dymku po najechaniu. „Panel skrótów” w menu `⋯` chowa panel, a okno zwęża się o jego szerokość. Układ zmieniasz w Ustawienia → Panel skrótów. Można mieć kilka grup (np. Edycja, Multimedia), każdą z własnym układem; klawiatura pokazuje grupę wybraną na tej stronie. W edytorze: kliknij przycisk w podglądzie i przesuń go strzałkami albo usuń; „Dodaj w tym rzędzie” / „Dodaj w nowym rzędzie” otwiera katalog skrótów w grupach (m.in. multimedia: odtwórz/pauza, utwory, głośność; okna i pulpity wirtualne; Teams) i „Własny skrót…” (opis i klawisze z list). Zestaw przycisków jest w pliku ustawień (`shortcuts`): `icon` to nazwa ikony (pliki z `wodzik/ui/icons/panel`, [Phosphor](https://phosphoricons.com), albo z `wodzik/ui/icons`) albo kod znaku z Segoe Fluent Icons (skróty z listy mają dla niego ikonę Phosphor, inne kody rysuje czcionka Windows), `text` to opis, `keys` skrót. Każdy rząd wypełnia całą szerokość panelu, przyciski dzielą ją po równo. „Przycisków w rzędzie” (1–4, osobno dla każdej grupy, domyślnie 3) ustawia szerokość panelu, a z nią szerokość klawiatury; przy mniejszej liczbie dłuższe rzędy przechodzą do następnych, a jeśli grupa nie zmieści się w 7 rzędach, trzeba najpierw usunąć część jej przycisków.

## Makra

Ustawienia → Makra. Wywołanie: Fn, potem przypisany klawisz, albo kliknięcie na liście w panelu bocznym. Po Fn klawisze z makrami pokazują ich nazwy (litera klawisza w rogu); pełna nazwa pojawia się w dymku po najechaniu. W T9 pola (abc, def...) nie mają makr i po Fn są wyszarzone: makra uruchamiasz z panelu bocznego. Panel boczny pokazuje 5 makr: najpierw ostatnio użyte, potem pierwsze w kolejności ustawionej strzałkami ↑ ↓ przy makrach. Pozostałe są na swoich klawiszach.

```
Dzień dobry,{enter}{enter}Z poważaniem{enter}Jan Kowalski
{ctrl+a}{del}        skrót
{tab 3}              klawisz trzy razy
{media_play}         multimedia: media_play, media_next, media_prev, media_stop, volume_up, volume_down, volume_mute
{pause 300}          pauza 300 ms (wszystkie pauzy makra razem najwyżej 10 s)
{{ }}                zwykłe klamry
```

## Uczenie się i prywatność

- Słowo spoza słownika jest zapisywane po pierwszym wpisaniu, podpowiadane od drugiego. Od razu: przycisk `+ słowo` w pasku albo Ustawienia → Słownik.
- Zapamiętywane jest też, które słowo wpisujesz po którym i po których dwóch (tylko słowa ze słowników, od drugiego wystąpienia).
- Rzadkie słowa ze słownika, których używasz, awansują w podpowiedziach po 2 użyciach, tak jak słowa własne. Własne mogą zawierać cyfry (TERG4, mp3); same liczby nie są zapamiętywane.
- Swipe na QWERTY dopasowuje się do ręki: stałe celowanie obok klawiszy, kończenie za wcześnie lub za daleko i duży rozrzut są uwzględniane po co najmniej 30 słowach. Zapisywane są tylko odległości od klawiszy z ostatnich 300 słów; nie ma ich w eksporcie, a usuwa je „Usuń wszystkie moje dane”.
- Prawy klik na podpowiedzi usuwa słowo z podpowiedzi: własne jest zapominane, słownikowe blokowane. Przywracanie: Ustawienia → Słownik.
- Eksport i import danych: Ustawienia → Prywatność. Jeden plik `wodzik-dane.json` zawiera słownik osobisty, historię par, nazwy z trybu kodu i ustawienia. Przy eksporcie można go zabezpieczyć hasłem (co najmniej 8 znaków; bez hasła nie da się go odczytać ani wczytać, hasła nie da się odzyskać) albo zapisać zwykłym tekstem; po przeniesieniu i tak go usuń. Nie ma w nim makr (makro może wysłać dowolne klawisze, więc przepisz je ręcznie), pozycji okna ani przełączników „Ukryj na zrzutach ekranu” i „Nagrywaj gesty”. Import najpierw pokazuje, co jest w pliku (liczba słów i par, nazwy z trybu kodu, przyciski panelu z ich skrótami, programy do wykluczenia, liczba innych ustawień), i niczego nie wczytuje bez potwierdzenia. Słowa dokłada do obecnych, listę wykluczonych programów tylko poszerza, resztę ustawień zastępuje. Bierze tylko to, co klawiatura sama mogłaby zapisać: plik ponad 50 MB jest odrzucany, a słowa, pary, emotki i przyciski panelu za długie, za liczne albo z dziwnymi wartościami są pomijane.
- Nagrywanie gestów swipe (Ustawienia → Prywatność, domyślnie wyłączone) zapisuje ślad gestu z czasem ruchu, odczytane słowa, poprzednie słowo i to, czy słowo zostało w tekście. Służy do strojenia rozpoznawania; najwyżej 10000 gestów, przycisk obok usuwa je wszystkie.
- Tryb prywatny: przycisk z kapeluszem i okularami (incognito) na górnym pasku, obok `⋯` (zastąpił „Wstrzymaj uczenie” z menu). Działa jak pole hasła: bez podpowiedzi, poprawek, uczenia i podglądu, np. do hasła w programie, który nie oznacza pola hasła. Świeci, póki go nie wyłączysz, także po ponownym uruchomieniu. Samo wstrzymanie uczenia, z podpowiedziami: Ustawienia → Podpowiedzi.
- W polach haseł i w programach z listy wykluczonych (Ustawienia → Prywatność) nic nie jest podpowiadane, poprawiane ani zapisywane.
- Program nie łączy się z siecią („Wesprzyj Wodzika” tylko otwiera buycoffee.to w przeglądarce). Dane leżą w `%APPDATA%\Wodzik`:

| Plik | Zawartość |
|---|---|
| `settings.yaml` | ustawienia (zwykły tekst, w nim lista wykluczonych programów); makra zaszyfrowane |
| `settings.bad.yaml` | kopia pliku ustawień, którego nie udało się odczytać; powstaje tylko wtedy |
| `personal.dat` | własne słowa, historia par słów i nawyki ręki przy swipe'ie (same odległości od klawiszy), zaszyfrowane |
| `code-<język>.dat` | nazwy nauczone w trybie kodu, zaszyfrowane |
| `gestures.dat` | nagrane gesty swipe, zaszyfrowane; powstaje tylko po włączeniu nagrywania |
| `wodzik.log` | dziennik diagnostyczny, zwykły tekst bez wpisywanych słów: start, zamknięcie, pamięć co 15 min, błędy (typ i miejsce w kodzie), stos przy awarii; do 512 KB |

W `%LOCALAPPDATA%\Wodzik\cache` leżą gotowe indeksy słowników (bez danych użytkownika); stare wersje są usuwane same. Zapis plików jest odporny na awarię i wyłączenie prądu: zostaje stara albo nowa wersja, nigdy pusty plik. Plik, którego nie da się odczytać, nie jest nadpisywany po cichu: pojawia się komunikat w zasobniku. Plik eksportu (Prywatność → Eksportuj) jest zaszyfrowany tylko, gdy przy eksporcie podasz hasło. „Usuń wszystko” usuwa też nazwy z trybu kodu.

Program wyłączył się sam: w `wodzik.log` przy następnym starcie jest linia `note the session of … ended without exit`, a przy twardej awarii wcześniej `crash 0x…` ze stosem. Zaraz po niej druga linia `note` mówi, co o końcu tej sesji wie Windows: awaria zapisana w Dzienniku zdarzeń (kod wyjątku i moduł, np. `Qt6Gui.dll`), zawieszenie, ponowne uruchomienie Windows albo brak wpisu (zamknięcie z zewnątrz). Zamknięcie z wiersza poleceń: `Wodzik.exe --quit` (albo `python -m wodzik --quit`).

Szyfrowanie (Windows DPAPI) wiąże pliki z kontem Windows: chroni przed innym użytkownikiem i odczytem dysku, nie przed programem działającym na tym samym koncie. Wykrywanie pól haseł zależy od tego, czy aplikacja oznacza pole jako hasło. W polu hasła i w programie wykluczonym klawiatura nie pamięta wpisanych znaków, nawet w pamięci programu. Terminal (Windows Terminal, konsola, Git Bash, PuTTY, terminal VS Code) nie oznacza pytania o hasło (ssh, git, sudo), więc w nim nic nie jest poprawiane, pisane wielką literą, zapamiętywane ani pokazywane w podglądzie, a po Enterze klawiatura zapomina wpisaną linię; podpowiedzi i swipe działają.

### Przeniesienie na inny komputer

Plików z `%APPDATA%\Wodzik` nie kopiuj: są zaszyfrowane dla konta Windows na tym komputerze.

1. Tutaj: Ustawienia → Prywatność → Eksportuj do pliku, z hasłem.
2. Tam: uruchom Wodzika (kroki z „Uruchomienie”).
3. Tam: Ustawienia → Prywatność → Importuj z pliku, podaj hasło, sprawdź podsumowanie i potwierdź. Przepisz makra. Usuń plik eksportu.

## Bezpieczeństwo

Klawiatura widzi wszystko, co nią piszesz, więc jej zasady są proste: nic nie wychodzi z komputera, w hasłach nic nie zostaje, zapisane dane są zaszyfrowane.

**Co odczytuje z systemu i innych programów**

Wodzik musi wiedzieć, gdzie pisze, więc część rzeczy czyta. Z fizycznej klawiatury sprawdza tylko, czy wciśnięty jest Ctrl, Alt albo Win.

| Co | Po co | Kiedy |
|---|---|---|
| Przyciski myszy, położenie kursora, stan Ctrl, Alt, Win | klik poza klawiaturą (reset podpowiedzi), zaznaczenie tekstu, swipe | mysz co kilka ms, klawisze przed wysłaniem tekstu; bez hooków |
| Rodzaj aktywnego pola (UI Automation): hasło, pole liczbowe, tylko do odczytu, terminal | ochrona haseł, cyfry w polach liczbowych, wysuwanie klawiatury | po zmianie fokusu |
| Zaznaczony tekst w innym programie (UI Automation), do 20 000 znaków | przyciski zaznaczenia (wielkie litery, nawias, „+ słowo”) | po zaznaczeniu; zostaje w pamięci, nie na dysku |
| Schowek: początek tekstu albo to, że jest obrazem | podgląd „Wklej” (Ustawienia → Zaznaczenie, można wyłączyć), kontekst podpowiedzi po Ctrl+V (200 ostatnich znaków) | po skopiowaniu; treści oznaczonej przez menedżer haseł jako prywatna nie czyta |
| Nazwa programu i klasa okna na pierwszym planie | lista wykluczonych programów, terminale, Notatnik | po zmianie okna |

Zapisuje na dysk tylko pliki z tabeli w „Uczenie się i prywatność”: słowa i pary słów do podpowiedzi, nie ciągły tekst ani to, gdzie był wpisany.

**Co chroni i przed kim**

| Co | Przed kim / czym | Jak |
|---|---|---|
| Wpisywany tekst | siecią, firmą, „chmurą” | brak kodu sieciowego w programie i w paczce (budowanie przerywa się, gdy coś sieciowego wróci); 0 połączeń TCP i UDP w pomiarze |
| Hasła | zapamiętaniem, podglądem, słownikiem, poprawkami | pole hasła (`IsPassword`), terminal, programy z listy wykluczonych i tryb prywatny: bez podpowiedzi, poprawek, uczenia, podglądu i swipe, bufor pusty, T9 tylko multi-tap |
| Słownik osobisty, pary słów, makra, gesty | innym kontem Windows, kradzieżą dysku, skopiowaniem plików | szyfrowanie DPAPI dla konta Windows |
| Fizyczna klawiatura | podsłuchem | brak globalnych hooków klawiatury i myszy |
| Dziennik i raporty awarii | wyciekiem treści | bez wpisywanego tekstu; raporty awarii Windows bez sterty, w której leżą dane |
| Import danych | podrzuconym plikiem | podsumowanie i potwierdzenie przed wczytaniem, granice wartości, makra nigdy nie są importowane, nazwy ikon bez ścieżek sieciowych |
| Ekran | nagrywaniem i udostępnianiem ekranu | opcja „Ukryj na zrzutach ekranu” (domyślnie wyłączona) |

**Czego nie obiecuje**

- Program na tym samym koncie Windows ma te same uprawnienia co Wodzik: odczyta jego pamięć, może go zamknąć albo podmienić pliki w jego folderze. Tak samo administrator komputera.
- Słownik osobisty jest w pamięci odszyfrowany, a tekstów w pamięci programu (Python) nie da się wyzerować.
- Pole hasła jest wykrywane tylko, gdy aplikacja je tak oznacza. Programy, które tego nie robią (część aplikacji Java, gry), dodaj do listy wykluczonych (Ustawienia → Prywatność); lista działa po nazwie pliku programu.
- Pierwszy znak tuż po tym, jak inny program sam przeniesie kursor do pola hasła, może przez ok. 70 ms przejść zwykłą drogą (podgląd, pamięć; nie do słownika).
- Autoklik w polu hasła podświetla klikany klawisz przez czas zatrzymania: widać go z boku i na nagraniu ekranu, jeśli klawiatura nie jest ukryta na zrzutach.
- Makro z pauzą pisze dalej w oknie, które ma wtedy fokus. Okna uruchomione jako administrator odrzucają klawisze (pasek podpowiedzi to mówi).
- `settings.yaml` jest zwykłym tekstem, plik eksportu też, jeśli zapiszesz go bez hasła. Hasło chroni plik tylko tak, jak jest trudne do zgadnięcia: kto ma plik, może próbować haseł bez końca (każda próba kosztuje ok. pół sekundy).
- Program nie aktualizuje się sam (nie łączy się z siecią): nowe wersje z poprawkami trzeba pobrać ręcznie.

**Jak to sprawdzono:** przegląd kodu i danych od 2026-11-19 (pamięć, dysk, dane z zewnątrz, logi, wysyłanie klawiszy, sieć, instalacja, zależności), testy brakujących importów sieciowych, pomiar połączeń zbudowanego programu. Zależności przypięte sumami kontrolnymi, sprawdzane `pip-audit` (bez znanych podatności), lista składników paczki w `.cdx.json`. Instalacja bez uprawnień administratora, do folderu zapisywalnego tylko dla konta.

## Ograniczenia

- Nie wpisuje tekstu do okien uruchomionych jako administrator (Windows na to nie pozwala); po próbie pisania w takim oknie mówi to pasek podpowiedzi.
- T9 nie wpisze słowa spoza słownika; do tego służy QWERTY.
- Swipe po polach T9 jest mniej trafny niż na QWERTY.

## Dla programistów

```powershell
.\.venv\Scripts\pip install -e .[dev]
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe tools\e2e.py              # klika prawdziwe okno; nie używaj wtedy komputera
.\.venv\Scripts\python.exe tools\swipe_sim.py pl 1000
.\.venv\Scripts\python.exe tools\perf.py bench       # czas startu, pamięć, koszt kliknięcia i swipe'a
.\.venv\Scripts\python.exe tools\perf.py watch 120   # CPU i pamięć działającej klawiatury podczas pisania
```

Budowa danych: `tools/build_dicts.py` (listy słów), `tools/build_ngrams.py` (pary i trójki słów). Opis kodu: [docs/JAK-TO-DZIALA.md](docs/JAK-TO-DZIALA.md).

### Program dla innych (instalator)

```powershell
.\.venv\Scripts\pip install --require-hashes -r requirements-build.txt
winget install JRSoftware.InnoSetup --scope user    # raz: kompilator instalatora
.\.venv\Scripts\python.exe tools\build_exe.py       # dist\Wodzik-<wersja>-setup.exe, .zip i lista składników .cdx.json
```

Wersje zmienia się w `requirements-build.in`, a `requirements-build.txt` (z sumami kontrolnymi wszystkich pakietów) generuje `pip-compile --generate-hashes --allow-unsafe --strip-extras --no-emit-index-url --output-file requirements-build.txt requirements-build.in` (pip-tools). Przed wydaniem: `pip-audit --require-hashes -r requirements-build.txt`.

Wydanie buduje GitHub Actions (`.github/workflows/build.yml`) po wypchnięciu tagu (`git tag v0.8.1; git push origin v0.8.1`) albo ręcznie (Actions → build → Run workflow): testy, bootloader PyInstallera kompilowany ze źródeł (gotowy z pakietu antywirusy częściej zgłaszają), instalator, ZIP i `.cdx.json` jako artefakt `wodzik-unsigned` (90 dni). Tag przygotowuje też szkic wydania z plikami, sumami SHA-256 i opisem z `CHANGELOG.md`, publikowany ręcznie. Lokalny `build_exe.py` ma gotowy bootloader: do prób, nie do publikacji.

Instalator (`installer/wodzik.iss`) instaluje dla bieżącego użytkownika, bez uprawnień administratora, do `%LOCALAPPDATA%\Programs\Wodzik`: skrót w menu Start, do wyboru uruchamianie z Windows i skrót na pulpicie. Przed aktualizacją zamyka działającą klawiaturę. Odinstalowanie (Ustawienia Windows → Aplikacje) usuwa program, autostart i indeksy słowników, a o słownik osobisty i ustawienia pyta. ZIP to ten sam program bez instalacji. Oba zawierają instrukcję (`INSTRUKCJA.txt`), `LICENSE.txt` i folder `licenses`, żadnych danych użytkownika. Program nie ma podpisu cyfrowego: Windows pokaże ostrzeżenie SmartScreen („Więcej informacji" → „Uruchom mimo to"), a firmowy antywirus może go zablokować.

## Źródła danych

| Dane | Źródło | Licencja |
|---|---|---|
| Listy słów | [wordfreq](https://github.com/rspeer/wordfreq) (m.in. OpenSubtitles, SUBTLEX), filtrowane słownikami Hunspell: polskim z [sjp.pl](https://sjp.pl) i angielskim ze SCOWL | wordfreq: CC BY-SA 4.0; słownik polski: GPL / LGPL / MPL / Apache 2.0 / CC SA; SCOWL: licencja typu MIT |
| Pary i trójki słów | polskie: zdania [Tatoeba](https://tatoeba.org), dialogi z [Wolnych Lektur](https://wolnelektury.pl), stenogramy Sejmu i Senatu [ParlaMint-PL](http://hdl.handle.net/11356/1912) 4.1; angielskie: zdania Tatoeba | Tatoeba: CC BY 2.0 FR; Wolne Lektury: domena publiczna, CC BY-SA, Licencja Wolnej Sztuki; ParlaMint: CC BY 4.0. Pliki polskie na CC BY-SA 4.0, angielskie na CC BY 2.0 FR |
| Interfejs | PySide6 (Qt for Python) | LGPLv3 |
| W programie .exe także | Python, NumPy, PyYAML | PSF, BSD, MIT |
| Nazwy i słowa kluczowe emoji | [Unicode CLDR](https://cldr.unicode.org/) 46 (polskie adnotacje) i lista emoji Unicode 15.1 | Unicode License V3, tekst w `licenses/Unicode-CLDR-LICENSE.txt` |
| Ikony panelu skrótów i strzałek paska | [Phosphor](https://phosphoricons.com) 2.1.1 (Bold), pliki w `wodzik/ui/icons/panel` | MIT, tekst w `wodzik/ui/icons/panel/LICENSE.txt` |
| Ikona trybu prywatnego | [Lucide](https://lucide.dev) 1.73.0 (ikony klawiszy są własne) | ISC, tekst w `wodzik/ui/icons/LICENSE.txt` |
| Czcionka | [Inter](https://rsms.me/inter/) 4.1 (Regular, Medium, SemiBold, Bold), pliki w `wodzik/ui/fonts` | SIL Open Font License 1.1, tekst w `wodzik/ui/fonts/LICENSE.txt` |

## Licencja

Copyright (C) 2026 Paweł Giziński. Autor programu Wodzik.

Wodzik jest wolnym oprogramowaniem: kod na licencji GNU GPL w wersji 3 lub późniejszej ([LICENSE](LICENSE)). Wolno go używać, zmieniać i rozpowszechniać, także zmienione wersje, pod warunkiem udostępnienia ich kodu na tej samej licencji. Program jest bez gwarancji. Dane, biblioteki i ikony z tabeli powyżej zachowują swoje licencje; noty i pełne teksty są w folderze [licenses](licenses) (`THIRD-PARTY-NOTICES.txt`).
