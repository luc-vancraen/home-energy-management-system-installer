# Wijzigingen

## 1.6.2 (23 december 2026)

- **Een vastgelopen meting herstelt zichzelf.** Antwoordt de meter heel traag, dan breekt het systeem de meting na 15
  seconden af en probeert het opnieuw. Voordien kon het meten dan stilvallen zonder melding; nu vertrekt ook in dat geval
  de mail "geen metingen" (als mail aanstaat).
- Valt het meetprogramma om een andere reden stil, dan wordt het na 5 minuten vanzelf herstart (met een tweede meter: na
  hoogstens 7 minuten).
- Je hoeft niets in te stellen.

## 1.6.1 (22 december 2026)

- **Contract met een ingangsdatum.** Verander je van contract of leverancier, vul dan bij Instellingen, Contract en tarief de
  eerste dag van het nieuwe contract in (nieuw veld "Dit contract geldt sinds") en daaronder de nieuwe prijzen. De dagen
  daarvoor blijven gerekend met je vorige contract. De datum mag tot een jaar in de toekomst liggen.
- Verander je niet van contract, dan verandert er niets.

## 1.6.0 (22 december 2026)

- **Nieuwe tarieven, elk jaar vanzelf gevonden.** Het systeem zoekt elke ochtend naar nieuwe nettarieven (Fluvius, voor
  jouw netgebied), federale heffingen en de tariefkaart van je leverancier. Bij Instellingen, Contract en tarief zie je oud
  en nieuw naast elkaar; er verandert niets tot je op **Toepassen** klikt. Het dashboard en het dagrapport melden het ook.
- **Kosten met een ingangsdatum.** Een nieuw tarief geldt vanaf zijn eigen datum: vroegere dagen blijven gerekend met het
  tarief van toen. De Fluvius-tarieven van **2027** zitten er al in (voor alle Vlaamse netgebieden).
- **Correctie federale accijns.** De accijns op elektriciteit daalde op 1 augustus en op 1 november 2026 (de aparte
  energiebijdrage verviel) en daalt verder op 1 januari 2027, 2028 en 2029. Vorige versies rekenden met het bedrag van begin
  2026, dus iets te duur. Na bevestiging worden ook de dagen sinds 1 augustus 2026 juist herrekend.
- **Leverancier kiezen uit een lijst.** Bij EnergyVision, Eneco, Mega, Ebem en Ecopower leest het systeem de bijdrage voor
  groenestroom en WKK zelf van de tariefkaart. Bij de andere leveranciers krijg je rond nieuwjaar een herinnering met de link.
- De energieprijs van je contract wordt nooit vanzelf aangepast. Uitzetten kan met "Zelf nieuwe tarieven zoeken en melden".
- De installer zet er het pakket poppler-utils bij (om tariefkaarten te lezen); zonder dat pakket werkt al de rest gewoon.

## 1.5.2 (21 december 2026)

- Instellingen, onderdeel Mail: uitleg voor een Apple-mailbox (@icloud.com of @me.com). Daar heb je een
  **app-specifiek wachtwoord** van Apple nodig (account.apple.com → Inloggen en beveiliging → App-specifieke
  wachtwoorden); mailserver smtp.mail.me.com, poort 587. Ook de foutmelding bij een geweigerd wachtwoord vermeldt dit.

## 1.5.1 (20 december 2026)

- Tweede meter: bij het aanzetten vraagt Instellingen nu een naam voor **beide** meters (verplicht en verschillend),
  zonder voorgestelde naam: je kiest zelf. Het overzicht meldt het als een naam ontbreekt.
- Algemene voorbeelden in de uitleg (bv. woning en bijgebouw, woning en praktijk, twee appartementen).

## 1.5.0 (20 december 2026)

- **Tweede meter.** Heb je twee digitale meters (twee aansluitingen met elk een eigen EAN, bv. woning en
  bijgebouw), dan meet het systeem ze nu allebei. Instellen op de pagina Instellingen, onderdeel **Tweede meter**: aanvinken,
  "Zoek mijn meter" voor de tweede dongle, een naam, het aantal fasen en de hoofdzekering. Elke meter heeft een eigen
  databank (`data/ems-meter2.db`), eigen kwartierpieken en capaciteitstarief, eigen kosten, een eigen dagrapport
  (`rapporten/meter2/`), back-up en mail, en een mail als hij niet meer meet. Contract, mail en marktprijzen zijn
  gedeeld; de maandindexen gaan naar beide meters.
- Op het dashboard wissel je bovenaan tussen de meters; de pagina's van meter 2 staan onder `/m2/` (bv. `/m2/tablet`
  voor een tweede wandtablet). Beide meters krijgen een naam naar keuze, die ook in de titel, de tablet,
  het dagrapport en de mails staat.
- Zonder tweede meter verandert er niets. Uitzetten kan altijd; de metingen van meter 2 blijven dan bewaard.
- "Mijn installatie" (vragenlijst voor later sturen met AI) vermeldt de twee meters.
- Kleine correctie in "Mijn installatie": de hoofdzekering werd niet getoond.

## 1.4.7 (20 december 2026)

- **Veel sneller op trage computers zoals een Raspberry Pi Zero.** Sinds 1.4.3 (gas en water met grafieken) las de
  startpagina bij elke weergave alle metingen van de afgelopen maand (bij een meting om de 10 s ruim 250.000 per
  meter) en rekende ze één voor één om; de tablet deed dat elke minuut. Op een Pi Zero duurde een pagina daardoor
  minuten en bleef de enige processorkern bezet. Nu vat de databank de metingen eerst per uur samen, en afgelopen
  uren blijven in het geheugen. Gemeten op een snelle pc met een echte databank: startpagina van 6,9 s naar 0,14 s,
  tablet van 4,9 s naar 0,2 s. De uitkomst is dezelfde (getest tegen de oude berekening, ook met gaten, meterfouten
  en de klokwissel).
- Kijken of er een gas- of watermeter is, doorzoekt enkel nog de getoonde periode. Zonder watermeter las dat
  vroeger bij elke weergave de hele tabel.
- Tijdstippen uit de databank worden sneller ingelezen (ook goed voor het dagrapport en de vermogensgrafiek).
- Na het starten rekent het dashboard gas en water al eens uit op de achtergrond, zodat ook de eerste pagina snel is.

## 1.4.6 (17 december 2026)

- **Mail bij een meetstop**: krijgt het meetsysteem een tijd geen metingen meer van de meter (netwerk weg, dongle uit,
  router herstart), dan volgt een mail "HEMS: geen metingen sinds ...". Zodra er weer gemeten wordt, volgt een mail
  met de onderbreking (van ... tot ..., duur, oorzaak). Stond de pc uit, dan komt die mail bij de eerste meting na het
  opstarten. Lukt mailen niet (vaak is het netwerk zelf weg), dan opnieuw elke 5 minuten, tot 24 uur.
- Werkt enkel met mail aan (Instellingen -> Mail). Nieuwe instelling "Melding als er zo lang niet gemeten wordt",
  standaard 15 minuten, 0 = geen melding (`[mail] meetstop_minuten`). Niet in demo-modus.

## 1.4.5 (17 december 2026)

- **Temperaturen in °C** in de weerberichten op de tablet (was enkel °).
- **Fasen in vermogen**: de balken bij L1/L2/L3 tonen het vermogen tegenover het maximum per fase
  (hoofdzekering × 230 V, bv. 25 A × 230 V = 5,75 kW) in plaats van de stroom.
- **Verticale as met getallen en raster** bij de marktprijs (c€/kWh) en bij "Vermogen vandaag" (kW) op de tablet.
- **Vermogensgrafiek op de startpagina en in het dagrapport**: de x-as loopt altijd over de hele dag (00:00–24:00,
  ook als er pas later gemeten werd), de y-as gebruikt nette stappen (0 / 0,2 / 0,4 … kW).
- **Duidelijkere uitleg** bij de vermogensgrafieken: geel = afname (opname uit het net), blauw = teruglevering
  (teruggave aan het net).

## 1.4.4 (17 december 2026)

- **Gasgrafiek op de tablet**: nieuwe kaart "Gas" in de tabletweergave met het gasverbruik per uur van vandaag (met
  het hoogste uur in de kop) en per dag over de laatste 7 dagen, met de waarde onder elke dag. Onvolledig gemeten
  dagen zijn gearceerd en met * gemarkeerd, dagen zonder meting tonen –. De kaart verschijnt enkel als de digitale
  meter een gasmeter doorgeeft.

## 1.4.3 (17 december 2026)

- **Gas op de startpagina, met grafieken**: nieuw blok "Gas en water" met verbruik en kosten van die dag en van deze
  maand, het gasverbruik per uur van die dag en per dag over de laatste 30 dagen (ook bij oudere dagen).
- **Fout opgelost: verbruik van een periode dat de pc uit stond, werd bij de eerste dag erna geteld.** Na enkele dagen
  uit toonde de tegel Gas bv. 85 m³ "vandaag" en telde de afname en teruglevering van die dagen mee. Nu telt een dag
  enkel wat gemeten is: een beginstand die meer dan een uur oud is, wordt niet gebruikt. Zo'n dag staat als
  "onvolledig gemeten, sinds HH:MM" vermeld; in de grafieken is ze gearceerd en met * gemarkeerd.

## 1.4.2 (17 december 2026)

- **Melding van een nieuwe versie**: mislukte het opzoeken van de nieuwste versie (bv. de pc was net opgestart en
  had nog geen internet), dan probeerde het dashboard pas een dag later opnieuw en verscheen de melding niet. Nu
  probeert het na een uur opnieuw.

## 1.4.1 (21 november 2026)

- **Back-up naar een NAS**: bij Instellingen > Algemeen staat nu stap voor stap hoe je een NAS (SMB: Synology, QNAP,
  Windows) door Linux laat koppelen. Het wachtwoord van de NAS komt in een apart bestand dat alleen root kan lezen;
  het meetsysteem vraagt of bewaart het nooit.
- Een back-upmap die op de schijf van deze pc zelf ligt, wordt geweigerd (meestal is de NAS of de USB-stick dan niet
  gekoppeld). Ook de ochtendback-up slaat de extra kopie dan over en meldt het, in plaats van ongemerkt de eigen
  schijf te vullen.
- Vragenlijst: kies je bij "Back-up naar" een NAS, dan vraagt ze naar de soort (SMB/NFS), het adres, de gedeelde map
  en of er een login nodig is (enkel de gebruikersnaam, nooit het wachtwoord). In `mijn-installatie.md` staat dan ook
  hoe de AI-assistent met dat wachtwoord moet omgaan.
- Vragenlijst: vragen die pas verschijnen bij meerdere antwoorden samen, worden in `mijn-installatie.md` nu ook
  correct weggelaten als ze niet van toepassing zijn.

## 1.4.0 (19 november 2026)

- **Versie zichtbaar**: onderaan het dashboard, de rapportenlijst en Instellingen staat de geïnstalleerde versie
  (de installer schrijft ze in het bestand `VERSIE`).
- **Melding bij een nieuwe versie**: het dashboard kijkt hoogstens één keer per dag op GitHub of er een nieuwere
  release is en toont dan bovenaan hoe je bijwerkt. Enkel melden, nooit zelf bijwerken; er gaat niets van jou mee.
  Uit te zetten bij Instellingen > Algemeen (`[update] controleren`).
- **Elke ochtend een back-up van je metingen**: samen met het dagrapport een gecomprimeerde kopie van de databank
  in `backup-db/` (de laatste 7), veilig terwijl het systeem meet. Optioneel ook naar een USB-stick of netwerkmap
  (Instellingen > Algemeen, `[opslag] backup_map`). Het dagrapport zegt of het gelukt is; terugzetten staat in LEESMIJ.
- Vragenlijst, stap **Toestellen zoeken**: korte uitleg in 3 stappen en de knoppen **Klaar** en **Opslaan en verder**,
  zoals bij de andere stappen (de gebruiker wist niet hoe verder te gaan).
- README: rubriek **Problemen?** met de meest gestelde vragen (meter niet gevonden, fout 599, dubbelklikken op
  `.sh`, dashboard niet op gsm, wachtwoord vergeten, kosten anders dan factuur, `bouw.py`), ook kort in het Engels.

## 1.3.2 (19 november 2026)

- Marktprijzen: bij een storing bij de bron (fout 5xx, bv. "fout 599" van ENTSO-E) zegt de melding nu dat de bron
  tijdelijk onbereikbaar is en dat het niet aan je token of instellingen ligt, in plaats van enkel "fout 599".
- README: stap voor stap installeren op een nieuwe Debian met bureaublad (ook in het Engels).

## 1.3.1 (19 november 2026)

- **Oogje** naast elk wachtwoordveld (beheerwachtwoord, kijkwachtwoord, mailwachtwoord, ENTSO-E-token, aanmelden):
  tik erop om te zien wat je typt, nog eens om het weer te verbergen. Handig bij lange tokens of op een tablet.

## 1.3.0 (19 november 2026)

- **Nieuw: starter `hems-bouwen-met-ai.sh`** (versie 1.1.0, apart bestand in de release): installeert een AI-agent
  (Claude Code, OpenAI Codex CLI, Gemini CLI of Kimi Code), haalt de laatste template op, maakt de projectmap
  `~/hems-ai` met git en zet een knop "HEMS bouwen met AI" in het menu. Stuurt niets aan.
- **Tabletweergave** op `/tablet`: een donkere pagina voor een tablet aan de muur of een oud scherm, met live
  energiestroom tussen net en huis (en per fase t.o.v. de hoofdzekering), het lopende kwartier tegenover het budget
  van het capaciteitstarief (met aftellen), de marktprijzen van vandaag en morgen (goedkoop/duur gekleurd, goedkoopste
  uur van de komende 12 u), afname, teruglevering en kosten van vandaag en deze maand, en het vermogen van vandaag.
  Werkt staand, liggend en op een gsm; knop voor volledig scherm; geen internet of externe bibliotheken nodig.
  Link "tabletweergave" bovenaan het dashboard, uitleg bij Instellingen > Dashboard.
- **Kaarten op de tablet**: andere programma's (bv. sturingsmodules gebouwd met de AI) tonen zon, batterij, auto,
  laadpaal, warmtepomp ... door een JSON-bestand te schrijven in `data/tablet/` (formaat in LEESMIJ). Met
  `stroom_w` komt het toestel ook in het stroomschema (zon/batterij/net naar huis, huis naar auto). Toestellen uit de
  vragenlijst zonder kaart verschijnen als "nog niet gekoppeld". Het meetsysteem leest die bestanden alleen.
- **Eigen foto's op de tablet**: bij Instellingen > Dashboard een foto opladen per toestel (auto, batterij, zon, ...);
  de browser verkleint ze eerst, ze blijft op de pc en verschijnt groot op de kaart van dat toestel. Een PNG met
  doorzichtige achtergrond (bv. een uitgeknipte auto) staat zonder vak en met een schaduw op de kaart.
- **Gas en water** op de tablet: verbruik van vandaag (m³ en liter) met vergelijking met gisteren tot hetzelfde uur,
  zodra de digitale meter een gas- of watermeter doorgeeft.
- **Gas- en watertarief** bij Instellingen > Gas en water (gas per kWh zoals op de factuur, met omrekening m³ naar kWh,
  netkosten en heffingen, vaste kosten en btw; water per m³ en vaste kosten, met btw). De tablet toont de kosten van
  vandaag en van deze maand in de tegels gas en water.
- Vragenlijst: nieuwe vraag "Hoeveel personen zijn er gedomicilieerd?" (verbruik inschatten, basistarief water).
- **Fout opgelost**: de waterstand werd nooit opgeslagen (verkeerde veldnaam); gas en water komen nu uit de lijst
  `external` van de HomeWizard P1 Meter (gas ook nog uit `total_gas_m3`).
- Tablet: **weer en zoninstraling** (Open-Meteo, gratis, locatie uit de gemeente; uit te zetten bij Instellingen >
  Dashboard), **hoogste kwartieren van de maand** en **vergelijking met gisteren tot hetzelfde uur**.
- `mijn-installatie.md` bevat nu ook de bedragen van je contract (energieprijs of formule, blok, injectie, netkosten
  en heffingen, vaste kosten, btw) zoals ingevuld op de pagina Instellingen, zodat de AI-assistent ze niet opnieuw
  vraagt. Ontbreekt de leverancier of de hoofdzekering, dan staat er "niet ingevuld".
- Installer: het slotoverzicht toont ook het adres van de tablet; met `--geen-services` staat er hoe je het systeem
  met de hand start (in plaats van commando's voor services die er niet zijn). LEESMIJ heeft daar nu een stukje over.
- Geen lege tussenkopjes meer, en de echte projectmap staat in de uitleg voor de AI.
- `verwijder.sh` weigert onbekende opties (vroeger startte bv. `verwijder.sh --versie` gewoon het verwijderen).

## 1.2.0 (18 november 2026)

- Nieuw: vragenlijst **Mijn installatie** (Instellingen → "Later sturing met AI"), voor wie later met een
  AI-assistent sturing wil laten bouwen volgens het HEMS-template. De vragen volgen blok A tot I van het template
  (doelen, aansluiting, zon, batterij, auto, toestellen, machine, weergave). Wat het systeem al weet (meter, fasen,
  gemeente, netbeheerder, contract, maandpiek), vult het zelf in.
- De antwoorden komen in `mijn-installatie.md` in de projectmap, te downloaden vanaf de pagina. De AI-assistent leest
  dat bestand en vraagt enkel nog wat ontbreekt.
- Toestellen zoeken op het thuisnetwerk (alleen lezen): HomeWizard, go-e Charger, Shelly. Thuisbatterijen worden
  bewust niet aangesproken (veel batterijen aanvaarden maar één verbinding).
- Het meetsysteem zelf verandert er niet door en stuurt nog altijd niets.

## 1.1.0 (18 november 2026)

- Eigen servicenamen: `hems-systeem-meter`, `hems-systeem-dashboard`, `hems-systeem-prijzen` en `hems-systeem-rapport`
  (waren `ems-*`). Zo botst het systeem niet meer met een ander systeem dat dezelfde algemene namen gebruikt.
- Bijwerken vanaf 1.0 zet de oude services van deze installatie vanzelf om. Services met een oude naam die bij een
  ander systeem horen, blijven onaangeroerd.
- `verwijder.sh` verwijdert enkel services die bij de eigen projectmap horen.
- Staat er al een HEMS-meetsysteem in een andere map, dan stopt de installer met uitleg in plaats van het te
  overschrijven.

## 1.0.0 (18 november 2026)

Eerste publieke versie.

- Installeren met vensters (zenity) op een pc met bureaublad, met menu's (whiptail) in een terminal, of met
  tekstvragen en opties voor scripts. Sudo-wachtwoord in een venster, voortgangsbalk, vrije poort, op het einde
  opent de browser de pagina Instellingen.
- Pagina Instellingen in het dashboard: meter zoeken en testen, contract, marktprijzen, installatie, mail,
  dashboardwachtwoord, tijdzone. Wijzigingen werken zonder herstart.
- Kosten zoals op een factuur: vast, dag/nacht, variabel, dynamisch en blok + variabel; maandindex officieel of
  geschat; netkosten, heffingen, capaciteitstarief op het gemiddelde van 12 maandpieken, vaste kosten, btw.
- Netkosten per gemeente (Vlaanderen): 285 gemeenten, 8 netgebieden, officiële Fluvius-tarieven 2026.
- Federale heffingen automatisch; groenestroom- en WKK-certificaten met een gangbare waarde.
- Snelkoppeling "HEMS Dashboard" in menu, op het bureaublad en bij GNOME in het dock.
- Updates bewaren de vorige programmabestanden in `backup/` (laatste 5 updates).
- Getest op Debian 13 (GNOME, Wayland) in een virtuele machine: installeren en bijwerken met vensters, meter zoeken
  op het thuisnetwerk. Ook in tekstmodus zonder bureaublad.
