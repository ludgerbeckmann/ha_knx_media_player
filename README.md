[![Validate](https://github.com/ludgerbeckmann/ha_knx_media_player/actions/workflows/validate.yml/badge.svg)](https://github.com/ludgerbeckmann/ha_knx_media_player/actions/workflows/validate.yml)
[![Tests](https://github.com/ludgerbeckmann/ha_knx_media_player/actions/workflows/tests.yml/badge.svg)](https://github.com/ludgerbeckmann/ha_knx_media_player/actions/workflows/tests.yml)
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/custom-components/hacs)

Eine Custom Integration, mit der sich **Media Player über KNX steuern** lassen: Play, Pause, Stopp, Vor, Zurück,
Lautstärke und mehr. Der aktuelle Zustand wird zurück auf den Bus gemeldet. Jeder Media Player ist ein **eigener
Eintrag** mit eigenem Gerät und eigenen Einstellungen. Alle Einstellungen sind Formulare in Home Assistant, es ist
kein YAML nötig.

Die Integration spricht nur die Standarddienste von `media_player` an. Sie funktioniert daher mit **Sonos**,
**Music Assistant** und jeder anderen Integration, die einen Media Player bereitstellt. Sie baut keine eigene
Busverbindung auf, sondern nutzt die offizielle **KNX-Integration** von Home Assistant (`knx.event_register`,
`knx.send`, Ereignis `knx_event`).

Das Prinzip stammt aus dem „KNX/Sonos-Connector“ von
[ha_housekeeper](https://github.com/ludgerbeckmann/ha_housekeeper), ist hier aber eigenständig, schlank und nicht
auf Sonos beschränkt.

## Funktionen

| Funktion | Beschreibung |
| --- | --- |
| [Befehle](#befehle-knx--media-player) | Play/Pause, Vor/Zurück, Stopp, Umschalten, Lautstärke absolut, Lauter/Leiser, Dimmen, Stumm, Zufall, Wiederholen |
| [Szenen](#szenen-und-start-der-wiedergabe) | Szenen 1–5 setzen Lautstärke und starten einen Sender, eine Quelle (z. B. Sonos-Favorit) oder ein Medium (z. B. Music-Assistant-Playlist) |
| [Sender](#sender) | Feste Senderliste (WDR 2 Münsterland, WDR 4, 1LIVE, Radio WMW, Energy NRW und Digital, Radio Bob und NRW) und Radio Browser, für jeden Player |
| [Wiedergabeoption](#szenen-und-start-der-wiedergabe) | Startlautstärke und Startsender/-quelle/-medium, damit nie eine alte hohe Lautstärke übernommen wird |
| [Rückmeldungen](#rückmeldungen-media-player--knx) | Spielt/Pause, Lautstärke, Stumm, Titel, Interpret, Album, Quelle, nächster Titel, Zufall und Wiederholen, auch als Antwort auf Lesetelegramme |
| [Grenzen](#einstellungen-des-players) | Lautstärkegrenze, Lautstärkeschritt, Verhalten des Pause-Befehls |

## Installation

**Schnellstart:**

1. Per HACS oder manuell installieren (siehe unten) und Home Assistant neu starten.
2. *Einstellungen → Geräte & Dienste → Integration hinzufügen → KNX Media Player*, den **Media Player** wählen (die
   Suche in der Auswahl findet auch Bereiche und Gerätenamen) und im nächsten Fenster mit **OK** bestätigen.
3. Beim Eintrag über **Konfigurieren** die Gruppenadressen eintragen, danach jederzeit ändern.

**HACS:** Menü (⋮) → *Benutzerdefinierte Repositories* → diese Repository-URL,
Kategorie *Integration* → „KNX Media Player“ installieren → Home Assistant neu starten.

**Manuell:** `custom_components/knx_media_player` nach `<config>/custom_components/`
kopieren und neu starten.

Voraussetzungen sind Home Assistant 2025.3 oder neuer, die eingerichtete
[KNX-Integration](https://www.home-assistant.io/integrations/knx/) und ein Media Player in Home Assistant.

**Pro Media Player gibt es einen Eintrag**; für weitere Lautsprecher den Vorgang wiederholen. Der Eintrag heißt wie
der Media Player; den Namen änderst du über *Neu konfigurieren*. Player, für die es schon einen Eintrag gibt, fehlen in
der Auswahl. Vor dem Anlegen zeigt ein Bestätigungsfenster, was du gewählt hast: Name, **Integration** (z. B. Sonos
oder Music Assistant), Bereich und Entity-ID als Liste; dieselbe Liste steht oben in den Optionen und bei *Neu konfigurieren*.
Das neue Gerät bekommt beim Anlegen den **Bereich** des Media Players
(der Entität, sonst ihres Geräts); später änderst du ihn wie bei jedem Gerät selbst, die Integration setzt ihn nicht
wieder zurück.

**Media Player wechseln:** Am Eintrag über das Menü (⋮) *Neu konfigurieren* einen anderen Media Player (z. B. von
Sonos zu Music Assistant) oder einen anderen Namen wählen. Alle Gruppenadressen und Einstellungen bleiben erhalten;
Quellen und Medien, die nur auf dem alten Player existieren, danach in den Optionen prüfen. Ein Media Player kann
nur zu einem Eintrag gehören.

## Bedienung der Einstellungen

**Konfigurieren** am Eintrag öffnet **eine Seite** mit Abschnitten; nur „Media Player“ ist aufgeklappt, die übrigen
sind eingeklappt. Leere Gruppenadressen werden nicht verwendet. Ist in der KNX-Integration ein ETS-Projekt
importiert, bieten die Adressfelder die passenden Gruppenadressen (nach Datentyp gefiltert) zur Auswahl an; freie
Eingabe ist weiter möglich.

Nach dem Speichern wird der Eintrag neu geladen und die Adressen werden bei der KNX-Integration neu angemeldet.
Die Seite prüft die Eingaben (ungültige Gruppenadresse, Szene ohne Auslöser).

## Befehle (KNX → Media Player)

| Feld | Datentyp | Wirkung |
|---|---|---|
| Play/Pause Schalter | 1 Bit | 1 = Wiedergabe, 0 = Pause |
| Nächster/Vorheriger Titel | 1 Bit | 1 = nächster, 0 = vorheriger Titel |
| Stopp | 1 Bit | 1 = Stopp |
| Play/Pause Taster | 1 Bit | 1 = zwischen Wiedergabe und Pause umschalten |
| Lautstärke absolut | 5.001 | 0–100 %, begrenzt durch die Lautstärkegrenze |
| Lauter/Leiser | 1 Bit | 1 = ein Schritt lauter, 0 = ein Schritt leiser |
| Relatives Dimmen | 3.007 | ein Schritt je Telegramm, Schrittcode 0 = Stopp |
| Stumm | 1 Bit | 1 = stumm, 0 = Stumm aus |
| Zufallswiedergabe | 1 Bit | 1 = ein, 0 = aus |
| Wiederholen | 1 Bit | 1 = Warteschlange wiederholen, 0 = aus |
| Szenenadresse | 17.001 | startet Szene 1–5 |

### Einstellungen des Players

*Lautstärkegrenze* (Maximum über KNX), *Lautstärkeschritt* (für Lauter/Leiser und Dimmen), *Pause-Befehl* und *Umschalten reagiert auf*.

**Umschalten reagiert auf:** Gilt für den *Play/Pause Taster* und für Szenen mit Umschalten. Standard ist **nur 1**. Mit **1 und 0** schaltet jeder
Tastendruck um; das ist für Taster gedacht, die abwechselnd 1 und 0 senden und den Zustand nicht kennen. Bei Szenen pausiert die 0 dann nicht mehr
fest. Nicht wählen, wenn auch ein „Zentral aus“ auf diese Adressen sendet, sonst startet er einen stehenden Player.

**Pause-Befehl:** Er legt fest, was ein Pause-Befehl auslöst (Play/Pause-Schalter = 0, Szene „aus“, Taster „Play/Pause umschalten“ bei laufender
Wiedergabe). Der **Stopp**-Befehl stoppt immer.

- **Automatisch** (Standard): Livestreams stoppen, alles andere pausiert. Als Livestream gilt ein Inhalt, für den der Player keine Dauer meldet (Radio);
  Titel, Alben und Hörspiele haben eine Dauer und werden pausiert, sodass du später dort weiterhörst.
- **Immer pausieren** oder **Immer stoppen**: unabhängig vom Inhalt.
- Ältere Einstellungen („Stoppen statt Pause“ mit oder ohne Haken) bleiben unverändert, bis du die Optionen neu speicherst; dann wird daraus
  „Immer stoppen“ bzw. „Immer pausieren“, nicht „Automatisch“.

## Szenen und Start der Wiedergabe

**Wiedergabeoption** (Abschnitt im Dialog): Startet ein Play-Befehl einen Player, der gerade nicht spielt, kann vorher eine
*Startlautstärke* gesetzt und eine *Startquelle* (z. B. ein Sonos-Favorit) oder ein *Startmedium*
(z. B. eine Music-Assistant-Playlist) gewählt werden. So wird nie eine alte, hohe Lautstärke übernommen.
Pausieren und bereits laufende Wiedergabe bleiben unberührt.

**Beim Start aus der Gruppe lösen** (Haken in der Wiedergabeoption): Ist der Lautsprecher mit anderen gruppiert,
löst er sich vor dem Start aus der Gruppe (`media_player.unjoin`) und spielt allein mit den eingestellten Optionen;
die übrigen Lautsprecher spielen weiter. Der Haken gilt auch für Szenen. Ohne Haken bleibt die Gruppe bestehen.
Schlägt das Lösen fehl, steht eine Warnung im Protokoll und der Start läuft trotzdem.

**Szenen 1–5:** Jede Szene kann eine Lautstärke setzen und einen Sender, eine Quelle oder ein Medium starten. Ausgelöst wird sie über
die Szenennummer auf der Szenenadresse oder über eine eigene 1-Bit-Adresse (1 = starten, 0 = Pause). Eine Szene
mit Quelle, Medium oder Lautstärke braucht die Szenenadresse oder eine eigene 1-Bit-Adresse.

Jede Szene kann dasselbe wie die Wiedergabeoption (Lautstärke, Quelle, Medium mit Typ, Sender) und zusätzlich:
- **Beim Start aus der Gruppe lösen** (je Szene, zusätzlich zum Haken der Wiedergabeoption).
- **Mit der 1-Bit-Adresse umschalten:** Mit eigener 1-Bit-Adresse startet 1 die Szene; läuft genau diese Szene schon, pausiert 1 stattdessen
  (ein Taster für Ein und Aus). Läuft eine andere Wiedergabe, wechselt 1 zur Szene. 0 pausiert immer (außer bei *Umschalten reagiert auf: 1 und 0*).
  So kann der kurze Tastendruck die Wiedergabeoption nutzen und der lange eine Szene mit anderem Sender.

- **Sender** (`media_player.play_media`): bei jedem Player, siehe [Sender](#sender).
- **Quelle** (`media_player.select_source`): z. B. ein Sonos-Favorit.
- **Medium** (`media_player.play_media`): Name oder URI einer Playlist, eines Albums, Interpreten, Titels oder
  Radiosenders, z. B. `library://playlist/7` oder `Radio Paradise`. Das ist der Weg für **Music Assistant**,
  dessen Player keine Favoriten als Quellen anbieten. Der Typ (Playlist, Album, Interpret, Titel, Radio) ist
  optional; leer = automatisch.
- **Auswahlliste bei Music Assistant:** „Medium“ bietet die **Playlists und Radiosender** deiner Music-Assistant-Bibliothek
  zur Auswahl an („Playlist · Name“, „Radiosender · Name“); das Feld zeigt nach der Auswahl den **Titel**, dahinter merkt sich der Eintrag die Adresse (z. B. `library://playlist/399`).
  Eigene Eingaben (Alben, Interpreten, Podcasts, Adressen von Spotify) sind weiter möglich. Die Liste wird beim Öffnen
  des Dialogs nur gelesen, höchstens 500 Einträge je Art. Ist der Player nicht erreichbar oder dauert die Abfrage
  länger als etwa 10 Sekunden, bleibt „Medium“ ein Textfeld.
- **Vorrang:** Sind mehrere gesetzt, läuft nur eines: **Quelle, dann Medium, dann Sender.** Die Sonos-Favoriten (Quelle) und die Music-Assistant-Bibliothek
  (Medium) liefern Cover, Titel und Interpret mit; ein direkter Stream oft nicht. Der Sender funktioniert dafür bei jedem Player und ist die Wahl,
  wenn es keinen Favoriten oder kein Bibliotheksobjekt gibt. Die Felder stehen im Dialog in dieser Reihenfolge.
- **Ersatz:** Lässt sich der Vorrangige nicht starten, geht es mit dem Nächsten weiter, das du gesetzt hast. Typisch ist ein **Sonos-Favorit, der fehlt**, weil Sonos nach einem
  Neustart von Home Assistant die Favoritenliste nicht geladen hat (im Protokoll steht dann „Could not find a Sonos favorite“): Mit einem zusätzlich gesetzten
  Sender spielt dann der Sender, zwar ohne Cover, aber es läuft. Im Protokoll steht eine Warnung mit Eintrag, Player, dem Grund und dem Ersatz, zum Beispiel
  „Zimmer Marike: Quelle 'WDR2 Münsterland' lässt sich auf media_player.zimmer_marike nicht starten (…); weiter mit Sender 'WDR 4'“. Ist nichts weiter gesetzt, steht
  „kein Ersatz eingestellt“ und es wird nichts abgespielt. Der Sonos-Favorit wird dabei nicht verdrängt: Solange er sich starten lässt, spielt immer er.
- **Der Dialog zeigt nur die passenden Felder:** Bei einem **Sonos**-Player gibt es nur die *Quelle* (Favoriten und
  Playlists aus der Quellenliste des Players), bei **Music Assistant** nur *Medium* und *Typ*. Bei jedem anderen Player
  stehen beide zur Wahl. Erkannt wird das an der Integration, die den Media Player bereitstellt. Beim Wechsel des
  Players über *Neu konfigurieren* werden gespeicherte Felder entfernt, die zum neuen Typ nicht passen.

## Sender

Das Feld **Sender** (Wiedergabeoption und Szenen) gibt es bei **jedem** Player, unabhängig von der Integration. Die Liste ist durchsuchbar:

- **Radiosender (fest):** WDR 2 Münsterland, WDR 4, 1LIVE, Radio WMW, Energy NRW, Energy Digital, Radio Bob, Radio Bob NRW. Es wird der **Name** gespeichert; die Stream-Adresse steht in der Integration (`stations.py`). Ändert sie sich, gilt die Korrektur für alle gespeicherten Szenen. Die Liste lässt sich dort erweitern.
- **Radio Browser:** Ist die Home-Assistant-Integration *Radio Browser* eingerichtet, kommen ihre **lokalen** Sender (höchstens 100 km um dein Zuhause) und die 250 **beliebtesten** Sender dazu. Die Liste wird beim Öffnen des Dialogs nur gelesen, eine Stunde im Speicher gehalten und bleibt leer, wenn sie nicht erreichbar ist.
- Sonos und Music Assistant bekommen Radio-Browser-Sender als `media-source://radio_browser/…`-Adresse und lösen sie selbst auf (Sonos behandelt sie als Radio); bei anderen Playern löst die Integration die Adresse selbst auf.
- Eine frei getippte Adresse (`https://…`) wird direkt abgespielt.

Nach der Auswahl zeigt das Feld den **Titel** (z. B. „WDR 2 Münsterland“), nicht die Adresse. Beim Speichern merkt sich der
Eintrag zu jedem gewählten Titel aus Radio Browser oder Music Assistant die Adresse und schlägt sie beim Abspielen dort nach; gespeicherte
Szenen laufen daher auch ohne Abfrage des Verzeichnisses. Gleiche Titel mit verschiedener Adresse bekommen eine Nummer („Radio XY (2)“).
Ältere Einstellungen mit einer Adresse im Feld laufen weiter. Beim Öffnen der Optionen zeigt das Feld dafür gleich den Titel, wenn der Sender
in der Liste steht; beim Speichern wird daraus ein normaler Titel.

Ob Titel, Interpret und Cover ankommen, hängt vom Stream und vom Player ab. Direkte Stream-Adressen liefern Titel und Interpret meist aus den Metadaten des Streams; ein Sendersymbol als Cover gibt es dabei oft nicht. Die Adressen großer Anbieter (z. B. `edge68.streamonkey.net`) können sich ändern.

## Rückmeldungen (Media Player → KNX)

Änderungen werden automatisch gesendet; Lesetelegramme (`GroupValueRead`) werden beantwortet.

| Feld | Datentyp |
|---|---|
| Spielt / Pausiert | 1 Bit |
| Lautstärke | 5.001 |
| Stumm | 1 Bit |
| Titel, Interpret, Album, Quelle | 16.001 (14 Zeichen) |
| Zufallswiedergabe, Wiederholen | 1 Bit |
| Nächster Titel | 16.001 (14 Zeichen) |

Spielt der Player nicht, senden die Textadressen den *Text, wenn nichts spielt* (leer, wenn nicht gesetzt).

**Nächster Titel:** Die Integration fragt dafür die Warteschlange ab (`sonos.get_queue` bzw. `music_assistant.get_queue`), nur wenn das Feld belegt
ist. Er steht also nur bei Playlists und Alben zur Verfügung. Bei Radio, bei anderen Playern und bei Sonos mit Zufallswiedergabe wird der
*Text, wenn nichts spielt* gesendet.

## Entitäten

Je Eintrag entstehen ein Gerät mit

- **Schalter „KNX-Steuerung aktiv“**: pausiert alle Befehle und Rückmeldungen,
- **Sensor „Letzter KNX-Befehl“**: Zeitpunkt, Adresse, Aktion und Wert des zuletzt ausgeführten Befehls.

## Hinweise

- Die Anmeldung der Adressen bei der KNX-Integration gilt nur zur Laufzeit und wird alle 5 Minuten sowie nach
  einem Neuladen der KNX-Integration wiederholt.
- Ausgehende Telegramme (auch die eigenen Rückmeldungen) werden nie als Befehl ausgewertet.
- Ist der Media Player `unavailable`/`unknown`, werden Befehle ignoriert.
- Die Farben des Icons stammen aus dem KNX-Logo. „KNX“ ist eine Marke der KNX Association; diese Integration ist
  ein unabhängiges Projekt.

## Fehlersuche

- **Ohne Einstellung:** Spielt der Player nach einem Startbefehl (Play, Umschalten, Szene) nach 15 Sekunden nicht, steht eine Warnung im Protokoll:
  „Start über `10/0/4` (scene_toggle) ohne Wirkung: … steht auf ‚paused‘, zuletzt aufgerufen: Quelle ‚…‘“. Das heißt: Das KNX-Telegramm kam an und
  der Befehl lief ohne Fehler, der Player hat aber nicht gestartet (Player oder Netzwerk prüfen). Kam gar keine Warnung und passierte nichts,
  fehlt das Telegramm (Taster, ETS-Verknüpfung, Adresse); das zeigt der Sensor „Letzter KNX-Befehl“ und der Gruppenmonitor der KNX-Integration.
- **Debug-Protokoll** (Einstellungen → Geräte & Dienste → KNX Media Player → Debug-Protokollierung aktivieren): Zeigt je Telegramm Adresse, Wert und
  erkannten Befehl, jeden Dienstaufruf an den Player und warum ein Telegramm nichts auslöste.

## Entwicklung

```bash
pip install pytest-homeassistant-custom-component
pytest
```

Der Workflow `auto-release.yml` erstellt aus der Version in `manifest.json` bei jeder Änderung auf `main` Tag und
Release. Lizenz: siehe [LICENSE](LICENSE).
