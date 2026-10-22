# Acc-Tracker
Real-time and post-session telemetry analyzer with an in-game HUD and automated driver coaching for Assetto Corsa Competizione.

## Što radi

- **HUD u igri** (gornji desni kut) – trenutno vrijeme kruga, delta prema osobnom rekordu s delta trakom,
  zadnji / najbolji / rekord / predviđeni krug, sektori (ljubičasto = rekord, zeleno = najbolji u sesiji,
  žuto = sporije), gorivo, temperature i tlakovi guma, upozorenje kad si u borbi s drugim autom.
  HUD se prikazuje samo dok je ACC prozor u fokusu i ne prima klikove miša.
- **Aplikacija** kad nisi u igri:
  - *Pregled* – najbolji krug, teoretski najbolji (zbroj najboljih sektora), prosjek, konzistentnost, graf napretka
  - *Sesije* – svaka sesija s krugovima, sektorima i grafom vremena
  - *Staze* – za svaku stazu rekordna linija na karti, rekordi po autima i zavoji u kojima
    u prosjeku gubiš najviše vremena u odnosu na svoj rekord (s konkretnim savjetom)
  - *Svi krugovi* – svi krugovi sortirani po vremenu, filter po stazi / autu / validnosti
  - *Usporedba* – odaberi 2–6 krugova: delta vremena, brzina, gas, kočnica, mjenjač, volan po poziciji na stazi,
    usporedba sektora, karta s linijama vožnje (po krugu, po brzini ili obojano gdje gubiš / dobivaš)
    i analiza zavoj po zavoj: točka kočenja, brzina kroz apeks, koliko si promašio apeks, kada si na punom gasu
  - *Rekordi* – osobni rekord za svaku kombinaciju staze i auta

Svi krugovi se spremaju u `data/acc_tracker.db` (SQLite) zajedno s telemetrijom.

## Pokretanje

```
run.bat           # normalno, čita ACC
run.bat --demo    # lažni podaci, za isprobavanje bez igre
```

Prvo pokretanje samo napravi `.venv` i instalira pakete iz `requirements.txt`.

ACC mora biti u **borderless / windowed** načinu (Video → Display mode) da bi HUD bio vidljiv iznad igre.
Zatvaranje prozora aplikacije samo je skriva u tray – praćenje radi dalje. Izlaz: desni klik na ikonu → Izlaz.

## Struktura

```
core/accReader.py       čitanje ACC shared memoryja
core/lapRecorder.py     detekcija krugova, sektora, snimanje telemetrije
core/combatDetector.py  detekcija borbe / prometa (auto unutar ~25 m)
core/focusChecker.py    je li ACC prozor u fokusu
core/analysis.py        delta, teoretski najbolji, konzistentnost, zavoji, linije vožnje
core/db.py              SQLite baza
core/simulator.py       demo izvor podataka
UI/overlay.py           HUD
UI/dashboard.py         glavni prozor
UI/comparePage.py       usporedba krugova
UI/tracksPage.py        pregled po stazama
UI/trackMap.py          karta staze s linijama
```
