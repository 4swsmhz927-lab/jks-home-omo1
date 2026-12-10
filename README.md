# JK’s home · OMO1 Ú6

Jednoduchý spustitelný prototyp procesu **přidání a nastavení chytrého zařízení** podle TO-BE z Ú4 a analytického zadání Ú5.

**Autor:** Jan Koula · samostatné zpracování  
**Režim:** výuková simulace · skutečná zařízení ani servis se nekontaktují.

## Spuštění za minutu

Potřebujete Python **3.10 nebo novější** a moderní prohlížeč. Žádné další knihovny, instalace balíčků ani API klíče nejsou nutné.

1. Na GitHubu vyberte **Code → Download ZIP** a archiv rozbalte.
2. V terminálu otevřete rozbalenou složku s `server.py`.
3. Spusťte:

```sh
python3 server.py
```

Na Windows lze použít `py server.py`. Poté otevřete **http://127.0.0.1:8765**. Pokud je port obsazený, použijte `python3 server.py --port 8766` a odpovídající adresu. Ukončení: Ctrl+C.

Přihlášení je úmyslně simulované: **Jan Koula** spravuje první domácnost, **Eva** druhou. Volba účtu není produkční ověření identity. Nezadávejte skutečná hesla ani párovací kódy.

Databáze vznikne automaticky v `data/jks-home.sqlite3`. Restart serveru zachová případy, historii, čítače i servisní lhůty; je nutné znovu zvolit testovací účet. Pro oddělené testování lze použít `python3 server.py --db data/ukazka.sqlite3`.

## Rychlá ukázka

**Happy path:** Jan → Přidat zařízení → Úspěšné přidání → zahájit → potvrdit předvyplněnou identifikaci → zaškrtnout napájení a párovací režim → potvrdit → zadat název a místnost → uložit a otestovat → potvrdit převzetí. Výsledek: Zprovozněno, 1 párování, 0 náprav, 1 test.

**Výjimka:** nový případ → Neznámá chyba → servis → potvrdit identifikaci a přípravu → zkontrolovat předvyplněný tiket a odeslat → v Ovládání simulace postupně +8 h, +16 h, +24 h → potvrdit neúspěšné přidání. Připomínka a eskalace neruší čekání. Timeout sám případ neuzavře; uzavření vyžaduje potvrzení a úklid.

**Cílená náprava:** scénář Výpadek sítě → po přípravě se zobrazí síťový návod → potvrdit provedenou nápravu → opět potvrdit přípravu → konfigurace. Nápravy jsou nejvýše dvě, párovací pokusy nejvýše tři.

**Zrušení:** tlačítko Zrušit přidávání → potvrzovací dialog. Odmítnutí dialogu nic nemění; potvrzení zneplatní běžící operace a provede izolaci. Pozdní servisní odpověď případ neotevře.

## Ověření

```sh
python3 -m unittest discover -v
```

Testy používají dočasné databáze; nemění vaše uložené případy. Čtyři testy otevírají dočasný server pouze na lokální adrese. Ověřeno **39 testů / 39 úspěšných** dne 10. 12. 2026 na Pythonu 3.12. Viz [výsledek testů](test-results.txt), [protokol PDF](OMO1_T6_Koula_Jan_protokol.pdf) a [pokrytí a omezení](POKRYTI.md).

![Dokončené simulované přidání](happy-path.jpg)

## Struktura

- `engine.py` – procesní pravidla, transakce, SQLite, simulace zařízení a servisu, lhůty.
- `server.py` – lokální HTTP API, testovací relace, plánovač každých 0,5 s.
- `index.html`, `app.js`, `style.css`, `favicon.svg` – responzivní české rozhraní.
- `test_process.py`, `test_http.py` – procesní a integrační ověření.
- `POKRYTI.md`, `AI-PRACE.md`, protokol a snímky – důkazy a omezení.
- `TO-BE.bpmn`, `Zadani-U5.pdf` – návazné školní podklady.

## Rozhraní a technické chování

API je pod `/api`. Přihlášení: `POST /api/session {userId:"jan"}`; server vrátí HttpOnly SameSite cookie. `GET /api/cases`, `GET /api/cases/{id}` a export kontrolují příslušnost k domácnosti. `POST /api/cases` a `/api/cases/{id}/commands` vyžadují `Idempotency-Key`; příkazy navíc `expectedVersion`. Duplicitní příkaz má jediný efekt, konflikt verze vrací 409. Validace polí vrací 422. SQLite transakce zabrání částečnému potvrzení výsledku.

Servisní integrace používá `POST /api/integrations/service/replies` se samostatnou Bearer identitou. Pro externí lokální test lze nastavit `JK_SERVICE_TOKEN` před startem. Pokud není nastaven, vygeneruje se náhodný neveřejný token pro aktuální běh. Testovací tlačítka `/api/cases/{id}/reply` používají interní simulátor a vyžadují relaci vlastníka daného případu.

Čas je UTC (interně epoch sekundy), UI jej zobrazuje v místním pásmu. Simulace času platí po jednotlivých případech. Skok přímo přes 48 h provede timeout a zaznamená přeskočené připomínky, nikoli tři opožděné akce. Vypnutý server nic neodesílá; po restartu dohání lhůty. Posun simulovaného času je trvalý a neposouvá se zpět.

## Omezení a odevzdání

Jde o **lokální prototyp**, nikoli produkční IoT platformu. Server se váže pouze na `127.0.0.1`; tento projekt nenasazujte jako veřejnou službu. Není zde skutečné přihlášení, HTTPS ani reálné adaptéry výrobců. Režim jiný než `JK_MODE=simulation` server odmítne. Pro produkci je nutné doplnit identity, TLS, integrace a nezávislé bezpečnostní a zátěžové testy.

GitHub Pages neumí spustit tuto serverovou část. Pro zadání Ú6 je určen repozitář se spustitelnou aplikací a návodem; online nasazení není součástí tohoto odevzdání. Soukromý repozitář je potřeba zpřístupnit vyučujícímu, jinak mu samotný odkaz nestačí. Členství v GitHub Education nebylo ověřováno.

AI pomáhala s návrhem, implementací, testy a dokumentací. Průběh a kritické vyhodnocení jsou v [AI-PRACE.md](AI-PRACE.md). Odpovědnost za odevzdání nese autor.
