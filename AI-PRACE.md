# Podpora AI a kritické ověření

**Autor:** Jan Koula, samostatné zpracování. **Nástroj:** OpenAI Codex v desktopové aplikaci; navazující zadání Ú5 vzniklo s podporou ChatGPT/Codex. Nepoužit GitHub Copilot. Přesná varianta modelu se nedokládá.

## Hlavní zadání předaná AI

Nejde o dodatečně vymyšlené doslovné prompty. AI dostala zadání Ú6 v tomto chatu, místní dokument Ú5 a TO-BE. Klíčové části skutečně dodaných podkladů:

- Zadání Ú6: „odkaz na GitHub repozitář … s jednoduchou spustitelnou aplikací vytvořenou s podporou AI podle zadání z Ú5 a krátký protokol ověření (PDF, max. 2 strany)“.
- Zadání Ú6: „testovací scénář happy path a alespoň jedné výjimky“ a „co jste po AI ověřovali, opravovali nebo odmítli“.
- Ú5 F07: nejvýše 2 nápravy a 3 párování; opakované potvrzení nesmí zvýšit čítač dvakrát.
- Ú5 F10/F14/F16: úspěch až po testu a potvrzení vlastníkem; lhůty 8/24/48 h; zrušení z otevřených stavů a zneplatnění opožděných výsledků.
- Upřesnění autora v chatu: účet `4swsmhz927-lab`; „Jan Koula – samostatné zpracování“; následně „pokracuj“.

## Co AI vytvořila

Procesní engine, HTTP server a lokální simulátory, rozhraní HTML/CSS/JavaScript, automatické testy, návod, přehled trasovatelnosti a protokol. AI také pomocí prohlížeče provedla popsané interakční kontroly. Ověření není nezávislý lidský audit.

## Co bylo kontrolováno a opraveno

- Podmínky přechodů byly porovnány s Ú5 a ID prvků TO-BE. Testy kontrolují uložený stav a čítače, nikoli jen nápis na obrazovce.
- Při kontrole implementace doplněno zneplatnění běžícího funkčního testu při zrušení; pouhé zneplatnění párování nebylo dostatečné.
- Doplněna evidence neúplné servisní odpovědi, kterou lze přiřadit k tiketu. První verze vracela pouze 422 bez archivace, což neodpovídalo datovému zadání Ú5.
- V ovládání simulace upraveno zachování rozbaleného panelu po posunu hodin, aby šlo postupně ověřit 8/24/48 h bez opakovaného otevírání.
- Po změnách spuštěno 39 automatických testů. Ručně nástroji Codex zkontrolován happy path, servisní timeout, síťová náprava, zrušení, obnova po restartu a vybrané formuláře při 360 px.
- Záměrně se netvrdí, že úspěšný simulátor dokládá skutečné připojení zařízení, splnění servisního SLA nebo produkční bezpečnost. Všechny obrazovky jsou označeny jako simulace.

## Omezení závěrů

Nebylo prokázáno úplné splnění všech Must bodů Ú5 v produkci. Metriky F18 a zátěžový limit N03 jsou odložené. Skutečné přihlášení, integrace výrobců, úplný audit přístupnosti a provozní ověření zůstávají otevřené. Podrobný seznam v POKRYTI.md.

Autor odpovídá za odevzdání a musí být schopen vysvětlit průchod procesem i uvedené odchylky. Tvrzení o osobním ověření Janem Koulou nejsou v tomto protokolu nahrazována automatickým testováním AI.
