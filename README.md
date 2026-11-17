# MPR Remove BG

Windows-programma om in één keer de achtergrond van foto's te verwijderen (tot 100 foto's per batch).

## Downloaden

Download (versie 1.1.3, zonder tokens): https://litter.catbox.moe/9ksul5.zip

De link verloopt op 18 november 2026 rond 23:51 en werkt daarna niet meer. Nieuwe versies staan onder
[Releases](../../releases) in deze privérepo. Pak de zip uit en start `MPR Remove BG.exe`. Voor de cloudmodus en
de updatemelding is een `cloud_token.json` nodig, die je apart van de eigenaar krijgt.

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
- Donker, iets donkerder en licht thema; onthoudt je instellingen
- Updatemelding onderaan die knippert als er een nieuwe versie is; een klik downloadt de zip naar Downloads
- Foutenlogboek en versienummer in het venster

## Kosten van de cloudmodus (Modal)

De lokale modus is gratis. De cloudmodus draait op Modal en wordt per seconde afgerekend. Dit zijn schattingen op
basis van de Modal-tarieven, geen gemeten bedragen; het echte verbruik staat onder Billing in het Modal-dashboard.

Instelling: T4-GPU, 1 CPU, 2 GB geheugen, één container, 15 seconden keep-warm.

| Onderdeel | Tarief | Per seconde |
|---|---|---|
| T4-GPU | $0,000164 / s | $0,000164 |
| 1 CPU | $0,0000131 / core / s | $0,0000131 |
| 2 GB geheugen | $0,00000222 / GiB / s | $0,00000444 |
| **Totaal** | | **$0,0001815 / s** (ongeveer $0,65 per uur) |

| Situatie | Kosten |
|---|---|
| Eén foto, container warm (ongeveer 2 s) | ongeveer $0,0004 |
| Eén foto na een pauze (koude start ongeveer 70–80 s) | ongeveer $0,017 |
| Batch van 20 foto's, koude start | ongeveer $0,024 (ongeveer $0,0012 per foto) |
| Batch van 20 foto's, container warm | ongeveer $0,01 (ongeveer $0,0005 per foto) |
| Keep-warm na de laatste foto | 15 s ongeveer $0,003 · 30 s ongeveer $0,005 · 120 s ongeveer $0,022 |

- Je betaalt alleen voor de seconden dat de container draait, niet voor een abonnement per foto.
- Verwerk je meerdere foto's in één batch, dan verdeel je de koude start over alle foto's.
- Het gratis Modal-plan bevat normaal een maandelijks tegoed (waarschijnlijk $30; controleer dit in je dashboard).
  Stel in Modal een uitgavenlimiet in, zeker omdat het token gedeeld wordt.
