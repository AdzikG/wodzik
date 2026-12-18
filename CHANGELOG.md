# Zmiany

Wodzik nie aktualizuje się sam: nowa wersja to nowy instalator. Najnowsze na górze.

## Niewydane

## 0.16.0 (2026-12-18)

- T9: długie słowo, które wpisano co najmniej 3 razy (np. zastawka), jest od czwartego kliknięcia na początku paska, zaraz za słowem widocznym w tekście. Wcześniej stało daleko za krótszymi słowami z tych samych pól. Spacja dalej zostawia to, co widać. Rzadsze słowa wpisane w T9 do końca są teraz zapamiętywane tak jak na QWERTY (wcześniej tylko wybrane z paska).

- Spacja dopisuje polskie litery także wtedy, gdy słowo bez nich istnieje, a poprzednie słowo wyraźnie wskazuje na wersję z nimi: wiem, ze → wiem, że; kocham cie → kocham cię; mam nadzieje → mam nadzieję. Dotyczy słów klikanych litera po literze na QWERTY; słowa ze swipe'a, z paska i z T9 zostają bez zmian. Backspace zaraz po spacji albo przycisk `↶` przywraca wpisane. Wyłączysz razem z autokorektą w Ustawienia → Podpowiedzi → Autokorekta po spacji.

- Przytrzymany Backspace, gdy kasuje całe słowa, przyspiesza: cztery pierwsze słowa znikają w dotychczasowym tempie, następne coraz szybciej, najwyżej około ośmiu na sekundę. Puszczenie klawisza wraca do zwykłego tempa.

- Podpowiedzi na QWERTY biorą pod uwagę, w którym miejscu klawisza kliknięto: klik przy krawędzi może oznaczać literę obok, więc po pomyłce właściwe słowo częściej jest pierwsze, także w połowie pisania. Wpisany tekst się nie zmienia, spacja dalej nie podmienia nieznanych słów na podobne. Poprawione przy okazji: pomyłki między środkowym a dolnym rzędem (a i z, s i x, g i b) nie były rozpoznawane jako klawisz obok, a po niektórych błędnie wpisanych słowach klawiatura przycinała się na ułamek sekundy.

- T9 wybacza pomyłki: kliknięcie pola obok, kliknięcie o jedno za mało albo za dużo nie gubi już słowa. Liczy się też, w którym miejscu pola kliknięto: klik przy krawędzi może oznaczać sąsiednie pole. Gdy wpisane pola nie dają żadnego słowa, spacja wstawia najbliższe, a Backspace zaraz po niej przywraca to, co było.

- T9 dopisuje dalej do słowa, po którym stoi kursor (po skasowaniu końcówki ankieta → ankiet następne pole ciągnie to samo słowo), a po przecinku samo wstawia spację przed następnym słowem. Słowo spoza słownika po wielkiej literze ma dalej małe.

- Imiona i nazwy z początku zdania (Adrian, Gdynia) są zapamiętywane wielką literą. Wcześniej wystarczyło raz zacząć od nich zdanie, a Wodzik przestawał poprawiać je na wielką literę i podpowiadał małą. Słowa zapamiętane tak wcześniej poprawią się same przy pierwszym uruchomieniu.

- Nowe, własne ikony klawiszy: pełne kształty, których koniec rozsypuje się na kwadraciki. Mają je Backspace, Enter, Shift, emoji i dyktowanie oraz przyciski poprawiania słów. W tym samym stylu jest gałka Steru (kwadraciki w cztery strony) i znak trybu nurka (bąbelki są kwadratowe).

- Słowa spoza słownika ze swipe'a: gdy żadne słowo ze słownika nie pasuje do ruchu, na końcu odczytów w pasku pojawiają się litery odczytane z samego ruchu (np. numpy, pyside), bez polskich znaków. Nie są wpisywane same; wybrane zastępuje słowo i trafia do Twojego słownika. Trafne mniej więcej co trzeci raz; pojawiają się tylko, gdy klawiatura nie jest pewna słowa, albo po wyraźnie wolnym swipe'ie: zwolnij, gdy piszesz słowo, którego słownik nie zna. W wolnym swipe'ie litery, na których kursor się zatrzymał, ważą przy odczycie więcej. Wyłączysz w Ustawienia → Podpowiedzi → Słowa spoza słownika ze swipe'a.

- Nagrywanie gestów swipe zapisuje do 10000 gestów (wcześniej 3000).

- Panel makr po Fn: nazwy na wszystkich przyciskach mają tę samą wielkość, a za długa kończy się wielokropkiem (wcześniej długie nazwy były mniejsze). Po najechaniu na klawisz z makrem przy włączonym Fn dymek pokazuje pełną nazwę makra.

- Wskaźnik Stera jest dwa razy większy (w niskim oknie tyle, ile się mieści) i wyraźniejszy: krzyżyk i kółko przewijania mają cień i grubszy obrys, strzałki są pełne, aktywny kierunek ma poświatę, a napis nad nimi i punkt kursora są większe. Środek krzyżyka nie jest już pusty.

- Ster w polu tekstowym nie robi już klawiatury przezroczystej: zostaje widoczna, bo zaraz się na niej pisze. Przezroczysta robi się tylko przy przewijaniu.

- Ster jest o połowę wolniejszy: kursor w tekście i przewijanie. Zamiast suwaka „Czułość Steru” są dwa, osobno dla tekstu i dla przewijania (Ustawienia → Pisanie → Ster, 25–200%).

- Poprawione: wyraz ze swipe'a wpisany zaraz po przesunięciu kursora Sterem doklejał się do poprzedniego wyrazu bez spacji. Teraz po puszczeniu Steru Wodzik odczytuje z pola ostatnie 32 znaki przed kursorem i wie, że stoi tam wyraz. Nie czyta nic w polu hasła, w wykluczonym programie ani w trybie prywatnym; odczytu nie zapisuje i się z niego nie uczy.

- Poprawione: wyraz ze swipe'a zaraz po wklejonym linku doklejał się do niego bez spacji, bo Wodzik brał go za dalszy ciąg adresu. Teraz bez spacji idzie tylko adres, który piszesz sam, albo wklejony tekst kończący się np. na @, kropkę czy ukośnik.

- Poprawione: przycisk „Wklej” w pasku (np. z linkiem) stawia spację, gdy kursor stoi zaraz za wyrazem. Nie stawia jej przed kropką, przecinkiem ani nawiasem zamykającym ani po nawiasie otwierającym.

## 0.14.0 (2026-12-10)

- Nowy klawisz Ster: gałka za spacją (w T9 w miejscu Alt, a Alt w miejscu Win). Przytrzymaj ją i odsuń mysz: w polu tekstowym kursor idzie w bok po znakach, dalej po słowach, a na końcu skacze na początek albo koniec wiersza; w górę i w dół po wierszach, dalej po stronach. W arkuszu chodzi po komórkach. Gdzie indziej przewija okno, w które ostatnio kliknięto (strony, pliki, PDF-y), tym szybciej, im dalej odsuniesz mysz, choć kursor jest na klawiaturze. Z Shiftem zaznacza. Ruch idzie w jednym kierunku naraz: drobne odchylenie w bok albo w górę go nie zmienia. Na czas sterowania klawiatura robi się przezroczysta, a nad gałką widać, co się rusza: krzyżyk znaków, słów, wierszy i stron albo kółko ze strzałkami przewijania. Z autoklikiem wystarczy zatrzymać na nim kursor, a koniec to postój w środku. Kliknięcie pokazuje, co Ster robi w danym miejscu. Wyłączysz go i ustawisz czułość w Ustawienia → Pisanie → Ster; wyłączony oddaje miejsce spacji.

- Przycisk „Aa” przy tekście zaznaczonym w innym programie zmienia wielkość liter: ala ma kota → Ala ma kota → ALA MA KOTA → ala ma kota. Zaznaczenie zostaje, więc kolejne kliknięcia przechodzą dalej. Działa tam, gdzie przycisk nawiasu: jedna linia do 500 znaków, nie w trybie programowania. Shift zostaje zwykłym Shiftem (Shift+Enter, Shift+strzałki).

- Dwie spacje po słowie dają kropkę ze spacją, a następne słowo zaczyna się wielką literą, jak w telefonie. Po słowie ze swipe'a albo z paska wystarczy jedna spacja więcej. Wyłączysz to w Ustawienia → Podpowiedzi → Dwie spacje to kropka; nie działa w trybie programowania, terminalu i polu hasła.

- Swipe zaczęty przez pomyłkę na znaku obok litery (np. przecinek przy m, średnik przy l, minus przy p) działa: liczy się od najbliższej litery. Wcześniej takie przeciągnięcie nie wpisywało nic. Zwykły klik na znak dalej go wpisuje.

- Ikona Backspace ma grubszą linię, jak ikony panelu skrótów: lepiej widać ją zwłaszcza w ciemnym motywie.

- Poprawione: w trybie prywatnym, w polu hasła i w wykluczonych programach przeciągnięcie po literach rysowało ślad swipe, ale nic nie wpisywało. Teraz swipe jest tam wyłączony: bez śladu, przeciągnięcie działa jak klik.

## 0.13.0 (2026-12-07)

- Instalator pokazuje we właściwościach pliku wersję i prawa autorskie. Opis wydania prowadzi do zasad podpisywania (https://wodzik.app/podpis.html). Autor zapisany z polskimi znakami: Paweł Giziński.
- Przy literach za `. >` jest teraz `? /`: pytajnik jest znakiem głównym, ukośnik pod Shiftem. Dłuższe przytrzymanie `?` daje do wyboru `/ ! | \`.
- T9: pole 1 wygląda jak pola liter (`.,?!` tej samej wielkości, 1 w rogu). Klik daje kropkę, a kolejne szybkie kliki zmieniają ją na przecinek, pytajnik i wykrzyknik, jak litery w telefonie; spacja po słowie zostaje na swoim miejscu. Przytrzymanie ma domyślnie 1, potem `. , ? ! :`.
- T9: 0 jest na spacji, pod 8, jak w telefonie (małe 0 w rogu). Prawy klik, przytrzymanie albo Alt wpisuje 0, zwykły klik spację.
- Usunięte gesty na spacji (przeciągnięcie w lewo kasowało, w prawo wysyłało Enter), także ich przełącznik w Ustawienia → Pisanie: przy dłuższym trzymaniu spacji częściej przeszkadzały, niż pomagały. Spacja jest zawsze spacją; całe słowa kasuje przytrzymany Backspace po włączeniu Ustawienia → Pisanie → Backspace kasuje słowa.
- T9 ma większy najmniejszy rozmiar okna (540 × 220 z panelem skrótów), bo przy mniejszym klawisze i napisy były za bardzo ściśnięte. Po powrocie do QWERTY okno wraca do swojego rozmiaru.
- Poprawione: przy włączonym Caps Lock swipe wpisywał słowo z wielkiej litery (Wyraz) zamiast całego wielkimi (WYRAZ).

## 0.12.1 (2026-12-06)

- Nowa instalacja dostaje motyw w kolorach ikony i strony: Mist przy jasnym trybie Windows, Midnight przy ciemnym (wcześniej zawsze Graphite). Istniejące ustawienia się nie zmieniają.
- Motywy własne: przyciski panelu skrótów są większe, tak jak w motywach systemowych. Wgłębienie pod panelem obejmuje je teraz z zewnątrz (4 px), a nie zabiera im 10 px z każdej strony.
- Nowe ikony panelu skrótów (Phosphor, wariant pogrubiony): grubsze i czytelniejsze, w pełnym kolorze tekstu. Mają je wszystkie skróty z listy „Dodaj”, także te, które dotąd rysowały ikony z czcionki Windows; zapisane panele i grupy dostają je same, bez zmian w ustawieniach.
- Przyciski przy zaznaczonym tekście Kopiuj, Wytnij i Usuń mają ikonę przed nazwą, w dymku i w pasku podpowiedzi.
- Strzałki przewijania podpowiedzi są większe: przycisk wypełnia prawie całą wysokość paska, a strzałka jest wyraźniejsza.

## 0.12.0 (2026-12-06)

- Plik eksportu (Ustawienia → Prywatność) można zabezpieczyć hasłem: bez niego nie da się go odczytać ani wczytać. Eksport zawiera też nazwy z trybu kodu, osobno dla każdego języka programowania.
- Poprawione: w oknie „Własny skrót” przyciski i pola były niewidoczne, a przy nim i przy pytaniu o nazwę grupy panelu klawiatura nie działała, więc nazwy nie dało się wpisać Wodzikiem.
- Panel skrótów mniej rzuca się w oczy: przyciski mają odcień klawiszy z nazwą (Esc, Ctrl), a ikony są przygaszone jak ich napisy.

- Układ pełny: Backspace tylko w rzędzie cyfr, szeroki jak dolna część Entera, a Enter na dwa rzędy (od `q`–`p` do `a`–`l`), w kształcie odwróconego L jak na klawiaturach europejskich. Cyfry są przez to trochę węższe.

- Znaki przy literach jak na fizycznej klawiaturze: za `l` są `; :` i `' "` (zamiast nawiasów), za `m` `, <`, `. >` i `/ ?` (zamiast `? !`). Dłuższe przytrzymanie `/` daje do wyboru `? ! | \`. Nawiasy `( [` i `) ]` są na `&123` i `#+=`, gdzie przecinek, kropka i pytajnik mają nadal `;`, `:` i `!`.
- Układ pełny jak klawiatura fizyczna: `- _` w rzędzie cyfr obok `= +`, za `p` nawiasy `[ {` i `] }`. Cyfry są tak szerokie jak litery.
- `&123`: `+ ±` w miejscu `' "` (który jest przy literach), `| ~` obok `/ \`, `≤` i `≥` w rogach `<` i `>`, nowy klawisz `" „`. Na `#+=` nowe `≠` i `‰`.
- Klawisze z symbolem pod Shiftem wyglądają jak na klawiaturze fizycznej: znak z Shiftem mały nad cyfrą lub symbolem, oba na środku (wcześniej w rogu, gdzie w układzie pełnym `@` nachodziło na `2`). Cyfry i symbole są mniejsze i cieńsze od liter, a klawisze mają trzy odcienie: najjaśniejsze litery, ciemniejsze cyfry i symbole, najciemniejsze klawisze z nazwą. `_` nad `-` jest szeroką kreską, żeby nie wyglądał jak drugi myślnik.
- Nowe ustawienia (Ustawienia → Pisanie → Klawisze): „Polskie litery na klawiszach” chowa `ą`, `ę`, `ó`… z rogów liter (działają dalej), a „Cyfry pod przytrzymaniem” (bez układu pełnego) zabiera cyfry z q–p, więc przytrzymanie `e` od razu daje `ę`. „Znaki z Shiftem w kolorze” (domyślnie włączone) rysuje znaki nad cyframi i symbolami w kolorze akcentu motywu.

## 0.11.0 (2026-12-05)

- Nowy układ klawiszy. Ctrl jest w lewym dolnym rogu, po prawej z góry na dół Backspace, Enter, Shift i Del. Klawiatura ma jedną kolumnę więcej: za `p` są `- _` i `= +`, za `l` nawiasy `( [` i `) ]`, za `m` tylko `, . ?`. Każdy znak ma najwyżej jeden znak dodatkowy, widoczny w rogu klawisza (wcześniej pod przytrzymaniem kryło się po 4–7 znaków). Apostrof, cudzysłów i `@` są na `&123` i pod przytrzymaniem `&123`. Przy tej samej szerokości okna klawisze są o ok. 7% węższe.
- Shift wpisuje znak z rogu klawisza (`( → [`, `- → _`, `, → ;`) i pokazuje go na wierzchu, jak na fizycznej klawiaturze. Alt zostaje dla polskich liter: pokazuje tylko je, bez znaków w rogach, a pozostałe klawisze wyszarza.
- Rząd cyfr to teraz „Układ pełny” (Ustawienia → Pisanie), jak klawiatura fizyczna: `Esc 1 … 0 =` w górnym rzędzie (tak wysokim jak litery, wcześniej niższym), za `p` `- _` i `' "`, Backspace i łamany Enter (szerszy u dołu) po półtora rzędu na prawej krawędzi, Tab nad Caps Lock. Caps Lock pisze wielkie litery, znaki zostawia bez zmian; dwuklik w Shift (podpisany nazwą) też go zapala, klik w Shift gasi. Wszystkie znaki mają szerokość liter, szersze są tylko cyfry. Odstępy między klawiszami są wszędzie równe (wcześniej niektóre były o piksel większe). Klawisze nie są już ściśnięte po starcie, a przejście na T9 i z powrotem nie zmienia wielkości paska podpowiedzi.
- Dłuższe przytrzymanie `?` daje do wyboru `! / | \`. Znaki w rogach klawiszy stoją bliżej narożnika.
- T9: pole 1 to jeden klawisz `. , ?` jak w telefonie: klik wpisuje kropkę, prawy klik cyfrę 1, przytrzymanie daje do wyboru `, ? ! : 1 0`. Pierwsza strona symboli zaczyna się od cudzysłowów i nawiasów. Ctrl w lewym dolnym rogu.
- `&123` ma te same miejsca co litery i każdy znak na wierzchu: `{ } < >` osobno, `| ~`, `^ \``, `° …` parami; rzadkie znaki typograficzne na `#+=`.
- Po swipe'ie pasek jest krótszy: 3 inne odczyty gestu, gdy był wyraźny, 5, gdy mógł znaczyć różne słowa (wcześniej zawsze do 8, razem z innymi formami słowa). Kreska oddziela je od propozycji następnego słowa.
- Swipe na T9 częściej trafia słowo za pierwszym razem: też ocenia go mała sieć neuronowa, jak na QWERTY.
- Podgląd słowa podczas swipe'a jest spokojniejszy: pasek zmienia słowa dopiero, gdy zatrzymasz kursor, a nie przy każdym ruchu.
- Dymek nad zaznaczeniem pojawia się tylko przy tekście zaznaczonym tam, gdzie przeciągnięto albo kliknięto dwa razy. Przesunięcie okna czy dwuklik w pasek tytułu przy starym zaznaczeniu już go nie otwiera. Szybki dwuklik w słowo nie umyka.
- Przycisk „Wklej” w pasku ma na końcu „×”, który od razu go chowa.
- Caps Lock: dwuklik w Shift blokuje go także wtedy, gdy Shift już świecił (po kropce albo po jednym kliknięciu). Przytrzymanie Shift (i innych modyfikatorów) też blokuje.

## 0.10.0 (2026-12-04)

- Swipe na QWERTY rzadziej myli podobne słowa: najlepszych kandydatów porównuje też mała sieć neuronowa działająca na komputerze, bez internetu.
- Podczas swipe'a pasek pokazuje słowo, które wejdzie po puszczeniu przycisku, i dłuższe, które mogą z niego wyjść. Puszczenie przycisku na jednym z nich wpisuje je. Wyłączane w Ustawienia → Pisanie → Podgląd słowa.
- Po skasowaniu słowa ze swipe'a i powtórzeniu gestu skasowane słowo nie wchodzi drugi raz.
- Skasowane słowo ze swipe'a nie zostaje w historii par słów (wcześniej wzmacniało tę samą pomyłkę w przyszłości).
- Krótkie słowa ze swipe'a: gdy kursor nie dojedzie do ostatniej litery, częściej wchodzi zwykłe słowo („ma”, „jak”) zamiast rzadkiego („ms”, „jaj”). Krótkie rzadkie słowo ze swipe'a nie zapamiętuje się samo, dopóki nie wybierzesz go z paska.
- Po jednej lub dwóch literach pasek proponuje też częste słowo spod sąsiedniego klawisza („i”: „o”, „ns”: „na”).
- Podczas klikania słowa pisane niedawno są wyżej na pasku, więc do słowa potrzeba mniej liter. Ta pamięć nie jest zapisywana na dysku.
- Swipe na QWERTY uczy się ręki: gdy stale celujesz obok klawiszy, kończysz za wcześnie albo za daleko lub prowadzisz kursor niedokładnie, Wodzik po co najmniej 30 słowach zaczyna to uwzględniać. Przy celnych ruchach nic się nie zmienia.
- Ślad swipe'a to czysta linia bez poświaty: grubsza, gdy kursor zwalnia, cieńsza, gdy przyspiesza.

## 0.9.0 (2026-11-30)

- Znaki alternatywne w rogach klawiszy (ą, ś, cyfry) są wyraźniejsze: grubsze i, na motywach Wodzika, mniej przezroczyste.
- Spacja po cyfrze na `&123` wraca do liter: „2 kawy” bez przełączania. Nie w polu liczbowym, gdzie spacja dzieli grupy cyfr; wyłączane w Ustawienia → Pisanie → Litery po liczbie.
- „Pokazuj przy polu tekstowym” tylko wysuwa klawiaturę: kliknięcie w coś innego już jej nie chowa ani nie zanurza, a klawiatura schowana X-em albo zminimalizowana znów wysuwa się po kliknięciu w pole, także w tym samym programie.
- Tryb nurka (klawisz z bąbelkami na górnym pasku, obok incognito; domyślnie wyłączony): gdy kursor zjedzie z klawiatury, chowa się ona w małą pływającą ikonkę i odsłania tekst. Najechanie na ikonkę, klik w nią albo Ctrl+Alt+K przywraca klawiaturę w tym samym miejscu. Ikonka stoi nad rogiem klawiatury albo pod nią (idzie wtedy za klawiaturą) albo tam na ekranie, gdzie ją przeciągniesz; czasy, wielkość, krycie i miejsce w nowej zakładce Ustawienia → Tryb nurka, gdzie kursor na ustawieniach ikonki pokazuje ją na chwilę przy klawiaturze. Z „Pokazuj przy polu tekstowym” klik w pole wynurza klawiaturę.
- Otwarte okno ustawień pokazuje od razu przełączniki zmienione z klawiatury (np. tryb nurka, autoklik albo tryb kodu z górnego paska czy menu `⋯`).
- Menu ikony w zasobniku w kolorach i czcionce motywu, z zaokrąglonymi rogami. Nowe pozycje: tryb prywatny, „Przywróć położenie okna” (gdy klawiatura zniknęła za krawędzią ekranu albo na odłączonym monitorze), numer wersji i folder z dziennikiem.
- `Wodzik.exe` ma we Właściwościach (Szczegóły) wydawcę, opis i wersję; program budowany bez kompresji UPX. Antywirusy rzadziej biorą go za podejrzany.
- README i strona opisują, co Wodzik odczytuje z systemu i innych programów, po co i kiedy.
- Propozycje następnego słowa liczone z korpusów o jasnej licencji (polskie: Tatoeba, dialogi z Wolnych Lektur, stenogramy Sejmu i Senatu; angielskie: Tatoeba) zamiast z napisów filmowych OpenSubtitles. Mniej potocznych zwrotów w pasku, lepsze podpowiedzi w tekstach formalnych; własna historia par bez zmian.

## 0.8.0 (2026-11-26)

- Zaznaczony tekst można wziąć w nawias albo w cudzysłów: przyciski „( )” i „„ ”” w dymku nad zaznaczeniem (albo w pasku). Dla jednej linii do 500 znaków, bez emoji; nie w trybie kodu, gdzie edytor robi to sam.
- Podpowiedzi przycisków (np. trybu prywatnego) i kontrolek w oknie ustawień we własnym okienku w kolorach motywu, jak menu `⋯`, zamiast systemowego dymku.
- Mikrofon przygaszony i nieaktywny w polu hasła i w trybie prywatnym: nic nie jest tam dyktowane. Włączenie trybu prywatnego zamyka otwarte pisanie głosem; w polu hasła pasek prosi o zamknięcie jego panelu.
- Mikrofon wysyła już tylko Win+H (kolejne kliknięcie włącza lub wyłącza słuchanie), zamiast zamykać panel klawiszem Esc, który trafiał też do programu i nie zawsze działał. Panel zamyka jego X albo Esc. Klawisz nie gaśnie już przy otwartym panelu, gdy wcześniej był używany panel emoji albo schowka.
- Tryb prywatny: przycisk z kapeluszem i okularami na górnym pasku. Działa jak pole hasła (bez podpowiedzi, poprawek, uczenia i podglądu), np. do hasła w programie, który nie oznacza pola hasła. Wyłączany ręcznie. Zastąpił „Wstrzymaj uczenie” w menu `⋯`; samo wstrzymanie uczenia zostaje w Ustawienia → Podpowiedzi.

## 0.7.2 (2026-11-25)

- Mikrofon włącza i wyłącza pisanie głosem Windows; świeci, póki panel jest otwarty.
- T9: cyfry jak w telefonie, symbole i emotki na stronach; okno nie zmienia już szerokości.
- T9: Shift pokazuje wielkie litery na polach; z Fn pola są wyszarzone (makra z panelu).
- Ustawienie „Emotki”: emoji albo emotki tekstowe po uruchomieniu. Klawisz emoji świeci na emotkach.
- Pierwsze otwarcie emoji szybsze (ok. 130 ms zamiast 400–660 ms).
- Pole wzięte za liczbowe („Miejscowość / kod pocztowy”): litery wybrane ręcznie zostają do zmiany pola.
- Gesty spacji: nazwa języka mieści się między znaczkami (w T9 skrót „PL + EN”).

## 0.7.1 (2026-11-24)

- Okno ustawień i menu `⋯` w wyglądzie klawiatury, dopracowane według projektu.
- Wyraźniejszy tekst: ClearType na nieprzezroczystych klawiszach i w menu.
- Poprawianie wcześniejszego słowa działa w edytorach webowych (Teams); nazwa własna nie wypiera poprawnego słowa.
- Akcje zaznaczenia ustępują słowu wpisanemu swipe'em.

## 0.7.0 (2026-11-23)

- Nowy wygląd: klawisze jak prawdziwe, ślad swipe'a jako kometa, ikony Lucide.
- Poprawianie słowa wpisanego wcześniej: klik w podgląd tekstu, wybór słowa, zamiana, usunięcie albo wpisanie od nowa.
- Zmiana rozmiaru z zachowaniem kształtu klawiszy.
- Pod Fn klawisze pokazują nazwy makr, pod Ctrl i Win nazwy skrótów.
- Notatnik Windows 11 nie gubi już znaków.
- Poprawiony błąd schowka, który przy szybkim kopiowaniu zamykał program.
