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
