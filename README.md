# MPR Remove BG

Windows-programma om in één keer de achtergrond van foto's te verwijderen (tot 100 foto's per batch).

## Downloaden

Download de nieuwste versie vanaf de [GitHub-releasepagina](https://github.com/Pokabu07/mpr-remove-bg/releases/latest).

**Eenmalige overstap voor bestaande installaties:** versie 1.3.4 gebruikt de huidige ondertekeningssleutel. Oudere versies kunnen deze overgang niet automatisch vertrouwen. Download daarom de volledige zip van 1.3.4 handmatig, pak die uit in een nieuwe map en start `MPR Remove BG.exe` daar. Vanaf 1.3.4 werken ondertekende in-app-updates weer.

Pak de zip uit en start `MPR Remove BG.exe`. Alleen voor de optionele Modal-cloudmodus is een apart `cloud_token.json` nodig; lokale verwerking en ondertekende in-app-updates hebben dit bestand niet nodig.

## Systeemvereisten

- Windows 10 of 11.
- Internet is nodig om het model bij de eerste start te downloaden.
- Het lokale model draait op de CPU; een aparte GPU is niet nodig. Een moderne multi-core CPU en 8 GB RAM of meer zijn een praktische richtlijn; 16 GB RAM is aanbevolen voor grote foto's of soepel multitasken. De app stelt geen harde minimumgrens in.
- Onder 10 GiB RAM schakelt de app over op de zuinige ONNX-modus. Dit kan langzamer zijn. Op Windows gebruikt de CPU-cache daarnaast ongeveer 245 MB schijfruimte.
- De optionele cloudmodus voert het model uit op Modal: de pc heeft daarvoor geen GPU nodig, maar wel internet. De standaard Modal-container gebruikt een T4-GPU, 1 CPU en 2 GB RAM; de CPU-optie gebruikt 8 CPU's en 16 GB RAM. Cloudverwerking kost Modal-tegoed en stuurt de originele foto's naar de server.

## Functies

- Achtergrond verwijderen met het BiRefNet-model, lokaal op je eigen pc (foto's worden niet geüpload)
- Batchverwerking van meerdere foto's tegelijk, met voortgang en percentage onderaan
- Export op wit (exact `#FFFFFF`), zwart of transparant; schaduwen worden onderdrukt zonder de voorgrond aan te tasten
- Voorbeeld naast het origineel en bewerkbaar resultaat per foto
- Herstel- en gumkwast met instelbare grootte en een kwastcirkel die op de muis blijft
- Zoomen, schuiven (pannen) en ongedaan maken in de editor
- Automatisch bijsnijden en kwaliteitsinstelling; uitvoer als JPEG of PNG
- Originele foto's worden nooit overschreven
- Zuinige modus voor pc's met weinig werkgeheugen (< 10 GiB)
- Optionele cloudmodus (Modal, GPU): snel op zwakke pc's; hierbij verlaten de foto's je computer. Het lokale model wordt dan gestopt om geheugen vrij te maken
- Gedeelde Modal-status onderaan: groen ONLINE, rood OFFLINE, oranje OPSTARTEN en een geschatte afteltijd bij inactiviteit
- Donker, iets donkerder en licht thema; onthoudt je instellingen
- Ondertekende updates die gecontroleerd worden geïnstalleerd; bij een mislukte start wordt de vorige versie hersteld
- Foutenlogboek en versienummer in het venster

## Kosten van de cloudmodus (Modal)

De lokale modus is gratis. De cloudmodus draait op Modal en wordt per seconde afgerekend. Dit zijn schattingen op
basis van de Modal-tarieven, geen gemeten bedragen; het echte verbruik staat onder Billing in het Modal-dashboard.

Instelling: T4-GPU, 1 CPU, 2 GB geheugen, één container, vijf minuten keep-warm.

| Onderdeel | Tarief | Per seconde |
|---|---|---|
| T4-GPU | $0,000164 / s | $0,000164 |
| 1 CPU | $0,0000131 / core / s | $0,0000131 |
| 2 GB geheugen | $0,00000222 / GiB / s | $0,00000444 |
| **Totaal** | | **$0,0001815 / s** (ongeveer $0,65 per uur) |

| Situatie | Kosten |
|---|---|
| Alleen de vijf minuten keep-warm | ongeveer $0,054 |
| Eén foto, container warm (ongeveer 2 s), inclusief keep-warm | ongeveer $0,055 |
| Eén foto na een pauze (koude start ongeveer 70–80 s), inclusief keep-warm | ongeveer $0,068–$0,069 |
| Batch van 20 foto's (ongeveer 40 s), koude start en keep-warm inbegrepen | ongeveer $0,074–$0,076 |
| Batch van 20 foto's (ongeveer 40 s), warm gestart en inclusief keep-warm | ongeveer $0,062 |

- Je betaalt alleen voor de seconden dat de container draait, niet voor een abonnement per foto.
- Verwerk je meerdere foto's in één batch, dan verdeel je de koude start over alle foto's.
- Het gratis Modal-plan bevat normaal een maandelijks tegoed (waarschijnlijk $30; controleer dit in je dashboard).
  Stel in Modal een uitgavenlimiet in, zeker omdat het token gedeeld wordt.

### Tips om kosten te besparen

1. **Verwerk in grote batches.** De koude start (ongeveer 70–80 s, ongeveer $0,015) betaal je één keer per batch.
   In het voorbeeld hierboven kost één batch van 20 foto's ongeveer 0,37–0,38 dollarcent per foto;
   20 losse foto's na pauzes kosten veel meer.
2. **Verzamel foto's en verwerk ze achter elkaar.** Binnen de keep-warm-tijd start de container niet opnieuw op.
3. **Gebruik de lokale modus voor een paar foto's.** Lokaal verwerken is gratis en de standaardinstelling.
   Voor één foto is lokaal vaak goedkoper dan een koude start in de cloud.
4. **Houd rekening met de keep-warm-tijd.** De gedeelde container blijft na de laatste aanvraag maximaal vijf minuten
   warm; deze tijd wordt per gebruikte container afgerekend en nieuwe aanvragen verlengen de periode.
5. **Laat niet meer capaciteit draaien dan nodig.** Eén container met 1 CPU en 2 GB was genoeg in onze tests;
   meer CPU of geheugen maakte de koude start niet korter.
6. **Memory snapshots helpen hier niet.** In onze test werd de koude start trager (104–132 s tegen 67–82 s).
7. **Stel een uitgavenlimiet in** bij Billing in het Modal-dashboard en controleer het verbruik af en toe.
8. **Deel het cloud-token alleen met mensen die je vertrouwt.** Iedereen met het token verbruikt jouw tegoed.
   Trek het token in als het uitlekt.
9. **Verwerk geen dubbele foto's.** Elke foto kost rekentijd, ook als je hem al eerder hebt gedaan.

## Update log

Zie [CHANGELOG-NL.md](CHANGELOG-NL.md) voor alle versies (nu 1.3.4). Dit log wordt bij elke definitieve build bijgewerkt.
