# Trasovatelnost a známá omezení

Verze Ú6: 1.0, 10. 12. 2026. Zdroj: přiložené TO-BE.bpmn a Zadani-U5.pdf. „Ověřeno“ níže znamená ověřeno v simulaci, nikoli se skutečným zařízením. Testy označené AT/NT jsou konkrétní podmnožiny akceptačních scénářů Ú5; jejich počet není počet plně splněných požadavků.

| TO-BE | Ú5 / UC | Implementace a ověření |
|---|---|---|
| Init, PInit, Identity | F01–02 / UC01 | Načtení i ruční identifikace; AT01–02 |
| Compat, Incompat | F03 / UC01,05 | Nepodporovaný model bez párování a tiketu; AT03 |
| Net, Prepare, Join, Ready | F04 / UC01 | Obě větve musí skončit; síťový limit 30 s; AT04 |
| Attempt | F05 / UC01,02 | Logický pokus, limit 120 s; AT05. Síťový callback skutečného zařízení není implementován. |
| Triage, Action, Increment, PFailed | F06–07 / UC02 | Cílené návody, nejvýše dvě nápravy a tři párování; AT06–07 |
| Config, Save, Test | F08–09 / UC03 | Validace místnosti a parametrů, verze konfigurace, nejvýše dva testy; AT08–09 |
| Accept, Success | F10 / UC04 | PASS aktuální verze + potvrzení vlastníka; AT10 |
| Prefill, Review | F11 / UC05 | Identita, čítače a chyba předvyplněny; AT11 |
| Send, Wait | F12 / UC05 | Simulovaný externí tiket deduplikován podle caseId, lhůty až po převzetí; AT12 |
| Advice | F13 / UC05 | Obsahová validace, duplicita a pozdní odpověď; AT13, AT16 |
| Remind, Escalate, Timeout | F14 / UC05 | 8/24/48 h, dohánění po restartu; AT14, NT06 |
| ConfirmFail, CloseFail | F15 / UC05 | Potvrzení, úklid, izolace a konec; selhání úklidu zůstává otevřené; AT15 |
| CancelScope, CancelCleanup, CancelRecord | F16 / UC06 | Zneplatnění operací, testů a lhůt, izolace, oznámení servisnímu simulátoru; AT16 |
| Historie všech výše uvedených kroků | F17 / UC01–06 | Čtení nemění čítače; historie v SQLite, obnovení po restartu; AT17, NT05 |
| Přehled metrik | F18 (Should) | **Odloženo.** Počty na úvodní stránce nejsou metriky M1–M7; chybí sedmidenní dosledování M6. |
| Prefill, Review | F19 (Could) | Export historie s událostmi a časy; HTTP test ověřuje i zákaz cizího exportu. |

## Nefunkční požadavky

| Ú5 | Stav a důkaz |
|---|---|
| N01 | Autorizace domácností a samostatná servisní identita ověřeny na API. Přihlášení je pouze volba testovacího účtu, nikoli produkční autentizace. |
| N02 | Žádná skutečná tajemství nejsou požadována. Strukturované logy neukládají těla HTTP požadavků. Označené hodnoty `heslo=…`, `token=…` se redigují; NT02. Libovolné neoznačené tajemství v textu nelze spolehlivě rozpoznat; používat jen fiktivní data. Lokální HTTP, bez TLS. |
| N03 (Should) | **Odloženo.** Nebyl proveden benchmark P95 s 10 uživateli a 1 000 případy. |
| N04 | Transakce a verze v SQLite; 20 souběžných duplicit, konflikt verze, závod zrušení a převzetí. |
| N05 | Trvalé uložení; restart engine i ruční restart serveru; výpadek zápisu se nepotvrdí. |
| N06 | Plánovač běží každých 0,5 s, lhůty uložené v UTC. Testováno překročení hranic a dohánění. Dlouhodobá provozní SLA neměřena. |
| N07 | Běžná pole a tlačítka jsou nativní, fokus a textové chyby. Klávesnicí ověřena náprava, předání servisu, neúspěšné ukončení a oba výsledky dialogu zrušení. Identifikace i konfigurace při 360 px bez vodorovného přesahu. Úplný audit přístupnosti všech kombinací nebyl proveden. |
| N08 | Opakování simulace dává shodné logické výsledky. Produkční režim je odmítnut. Reálné adaptéry a jejich společný kontrakt zůstávají neimplementované. |

## Odchylky návrhu implementace od Ú5

1. Datové entity jsou pro malý prototyp uloženy jako agregát JSON v tabulce `cases`; deduplikace příkazů, zpráv a servisních tiketů má samostatné tabulky. Nejde o kompletní relační schéma z Ú5.
2. Čtení stavu operací je součástí detailu případu. Samostatný `GET /operations/{id}` z návrhu API není implementován. Výsledky zařízení vytváří místní plánovač; skutečné síťové callbacky a opakování transportu výrobce nejsou doložené.
3. Servisní síťové odeslání a připomínky končí v lokálním simulátoru, nikoli u skutečného technika. Pole stavů úloh a audit zachovávají význam TO-BE.
4. Neúplné korelované servisní odpovědi se archivují jako `invalid` a vracejí 422. Zprávu bez identifikovatelného tiketu nelze přiřadit k případu, proto se pouze odmítne.
5. U testovacího senzoru je měření deterministické 22,5 s platností a stářím 0 s; u světla simulovaná odezva 1 s. Tyto hodnoty nejsou měřením fyzického zařízení.

**Závěr:** implementovány hlavní a chybové větve procesu s doloženým ověřením. Prototyp není prohlášen za úplné produkční splnění Ú5; zejména skutečné adaptéry, kompletní N07 a metriky vyžadují další práci. V ověřených průchodech nebyl nalezen nesoulad rozhodovací logiky s TO-BE.
