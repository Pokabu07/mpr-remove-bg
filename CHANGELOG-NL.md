# Updatelog – MPR Remove BG

Per versie wat er nieuw of verbeterd is. Dit bestand wordt bij elke definitieve build bijgewerkt.

## 1.3.4

- Eenmalige sleutelovergang: bestaande installaties moeten de volledige 1.3.4-zip handmatig installeren; vanaf 1.3.4 werken ondertekende in-app-updates weer.
- De functie **Diagnostiek delen** en automatische rapportage zijn verwijderd. Oudere versies kunnen nog rapporteren totdat ze zijn bijgewerkt.
- Eigen Runware API-sleutel beheren via **API-sleutels**; de sleutel wordt voor het huidige Windows-account beschermd opgeslagen.
- Bij een afgewezen Runware-sleutel stopt de resterende wachtrij en geeft de app aan hoe je lokaal verder kunt.
- Het logboek kan als bewerkbare, opgeschoonde support-export worden gecontroleerd voordat je het deelt.

## 1.3.3

- Bij het starten vraagt de app of een beschikbare update nu of later moet worden geïnstalleerd.
- Als een kleine patch ontbreekt, gebruikt de app de ondertekende volledige zip en controleert na herstart of de nieuwe versie goed start.
- De versiepopup toont de drie nieuwste releases.

## 1.3.2

- Updates worden met Ed25519-handtekeningen gecontroleerd; installatie gebruikt een tijdelijke map en herstelt de vorige versie als de nieuwe versie niet goed start.
- Ook volledige update-zips worden gecontroleerd en de download- en uitpakgrootte zijn begrensd.

## 1.3.1

- Klik op de updatemelding installeert de update nu direct: alleen de gewijzigde bestanden worden gedownload, het programma sluit, past zichzelf aan en start vanzelf opnieuw. Geen hele zip meer uitpakken.
- Installaties van 1.3.0 of ouder hebben deze functie nog niet en downloaden 1.3.1 nog één keer als zip; daarna gaat het automatisch.

## 1.3.0

- Nieuwe Lite-weergave (knop "Lite modus"): compact, afgerond venster zonder standaard titelbalk, met eigen kop (verslepen, minimaliseren, sluiten), startknop en een tandwiel dat terugschakelt naar de volledige versie. De engine kies je met "Verwerking": Lokaal, Cloud of Runware.
- In de Lite-weergave verschijnen toegevoegde foto's als miniaturen met naam en status; na het verwerken verandert de miniatuur in het resultaat met witte achtergrond.
- Thema's werken weer goed: na gebruik van Lite bleef de achtergrond zwart in de thema's Licht en Iets donkerder. De titelbalk volgt nu ook het gekozen thema.
- Crash opgelost in de Lite-miniaturen wanneer een foto in de wachtrij niet meer op schijf staat.
- De Modal-kostenschatting wordt ook bijgewerkt wanneer de cloud net na een wachtrondje klaar is.
- Build: de pymatting-metadata zit er weer in (de tussenversies 1.2.8–1.2.9 gaven `Model laden mislukt`; die zijn niet uitgebracht).
- Niet op elk schermformaat getest.

## 1.2.7

- Klik op het versienummer rechtsonder toont een popup met de laatste 3 updates, in plaats van de logmap te openen.
- De Modal-status (`Modal: OFFLINE`, `OPSTARTEN...`, `ONLINE`) wordt elke 5 seconden bijgewerkt in plaats van elke 15 seconden.
- Niet op elk schermformaat getest; een volledige batch met lokale Rembg is na de fix niet opnieuw gedraaid.

## 1.2.6

- Lokale achtergrondverwijdering ("Rembg (Lokaal)") geeft in de gebouwde exe niet meer de fout `No package metadata was found for pymatting`. De build neemt de pymatting-metadata nu mee. De 1.2.5-exe heeft deze fout nog; gebruik 1.2.6.
- Het venster groeit niet meer onder het scherm wanneer een batch start. De ruimte voor de voortgangsbalk is vooraf gereserveerd, dus de indeling verandert niet als de balk verschijnt.
- De oranje status `Modal: OPSTARTEN...` is normaal: de gedeelde Modal-container start op. Het is geen fout.
- Parallel verwerken is ongewijzigd: maximaal 3 foto's tegelijk, zowel voor Modal als voor Runware (BiRefNet General).
- Build: het README-commando bevat nu `--add-data` voor de assets en `--copy-metadata pymatting`.
- Niet op elk schermformaat getest; een volledige batch met lokale Rembg is na de fix niet opnieuw gedraaid.

## 1.2.5

- BiRefNet General via Runware werkt weer; de Runware-sleutel staat in cloud_token.json naast het Modal-token.
- De knop "Runware API" is verwijderd; de sleutel wordt niet meer in de app ingevoerd.
- Pong: knop "Score resetten" toegevoegd.
- Uitleg bij de modelkeuze (hover) bijgewerkt naar de huidige modellen.

## 1.2.4

- De gedeelde Modal-status toont oranje OPSTARTEN wanneer de server opstart en het model laadt.

## 1.2.3

- Statusindicator voor de gedeelde Modal-server: ONLINE, OFFLINE of ONBEKEND, met een geschatte afteller bij inactiviteit.
- De server blijft na de laatste aanvraag maximaal vijf minuten warm in plaats van 15 seconden.
- De Windows-build bevat de Modal-client; het cloudtoken blijft apart.

## 1.2.2

- Optionele diagnostiek staat standaard uit en verstuurt alleen na toestemming beperkte systeem- en batchgegevens; geen foto's, bestandsnamen, paden of lokale logregels.
- Beheerdersdashboard toegevoegd; verslagen worden na zeven dagen verwijderd en kunnen bij uitschakelen direct worden ingetrokken.
- Systeemvereisten voor lokale verwerking en Modal-cloudverwerking verduidelijkt.

## 1.2.1

- Cloud aanvinken start nu meteen de Modal-server (ook zonder foto's), zodat de koude start van ±1 minuut al loopt
  terwijl je foto's toevoegt.

## 1.2.0

- Cloud koude start: tijdens het wachten op de eerste foto legt de statusbalk uit dat het opstarten ongeveer
  70 seconden duurt, met een teller.
- Kosten-indicator voor de cloudmodus: geschatte kosten van de huidige batch en van deze sessie (schatting, het echte
  bedrag staat in het Modal-dashboard).
- Voortgang per foto in de lijst: Gereed, In wachtrij, ⏳ Bezig..., ✓ Verwerkt, ✗ Mislukt.

## 1.1.3

- De melding "Nieuwe versie beschikbaar" knippert van de themakleur naar rood tot je erop klikt.

## 1.1.2

- De kwastcirkel blijft gecentreerd op de muis na zoomen of scrollen.

## 1.1.0

- Updatefunctie: bij het opstarten wordt gecontroleerd of er een nieuwe versie is (privé GitHub-repo, alleen het
  versienummer wordt opgehaald). Een klik op de melding downloadt de zip naar Downloads.
- Cloud aanvinken stopt het lokale model (meer vrij geheugen); uitvinken laadt het weer.
- Cloudserver: 1 CPU, 2 GB geheugen en 15 seconden keep-warm (goedkoper).
- `cloud_token.json` wordt ook gelezen uit `%LOCALAPPDATA%\MPR Remove BG\`, zodat het bij updates behouden blijft.

## 1.0.0

- Batches tot 100 foto's (was 20).
- Kwasten: ongedaan maken per streek (Ctrl+Z, 25 stappen) en pannen met de middelste muisknop.
- De kwastcirkel blijft op de muis tijdens zoomen en scrollen; zoomen gaat naar de muis toe.
- Foutenlogboek in `%LOCALAPPDATA%\MPR Remove BG\logs` (blijft op de computer).
- Zachtere, nauwkeurigere randen op wit, zwart en transparant; het maken van de uitsnede is sneller.
- Minder geheugengebruik op pc's met minder dan 10 GB RAM (zelfde resultaat).
- Onthoudt uitvoermap, achtergrond, formaat, bijsnijden, kwaliteit en thema.
- Experimentele cloudmodus (Modal), standaard uit, geblokkeerd op pc's met ongeveer 16 GB RAM of meer.
- Het venster opent altijd groot genoeg om alles te tonen.

## Voor 1.0.0 (eerste ontwikkelversies)

- Voortgangsbalk met percentage voor voorbeeld maken en batch verwerken, en een sneller voorbeeld.
- Herstel- en gumkwast om de uitsnede met de hand bij te werken, plus opslaan van de bewerking.
- Zoomen en pannen in de editor, kwastcirkel als cursor, en een correcte indeling van de editor.
- Bewerkbare uitsneden in de batch en een verwijderde voorbeeldknop (voorbeelden worden automatisch gemaakt).
- Eerste verspreidbare Windows-build (.exe).
