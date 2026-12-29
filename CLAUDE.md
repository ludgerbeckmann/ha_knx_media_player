# CLAUDE.md – Projektkontext

Home-Assistant Custom Integration `knx_media_player` („KNX Media Player“): steuert beliebige
`media_player`-Entitäten (Sonos, Music Assistant, …) über KNX-Gruppenadressen und meldet den Zustand zurück.
Vorbild ist der „KNX/Sonos-Connector“ in `ludgerbeckmann/ha_housekeeper` (`knx_sonos.py`), hier eigenständig
und ohne Hub/Untereinträge, Profile oder ältere Listen.

## Architektur

- **Ein Config-Entry je Media Player** (`data = {"player": <entity_id>}`, `unique_id` = Entity-ID). Alle Einstellungen
  liegen flach in `entry.options` (Options-Flow, eine Seite mit Abschnitten); der Controller liest `{**data, **options}`.
  Änderungen an den Optionen laden den Eintrag neu (Update-Listener in `__init__.py`).
- `controller.py`: `KnxMediaPlayerController` – nutzt nur `knx.event_register`, `knx.send`, Ereignis `knx_event`
  und die Dienste von `media_player`. `build_commands()` / `build_status()` bilden aus den Feldern Befehle und
  Rückmeldungen. Eigene Rückmeldungen (`direction != "Incoming"`) werden nie als Befehl gewertet. Die Adressanmeldung wird
  alle 5 Minuten und nach `event_knx_reloaded` wiederholt. Zustand (`enabled`, `last_command`) liegt in einem `Store`.
- `stations.py`: feste Senderliste `STATIONS` (Name → Stream-Adresse, ohne `edge`-Servernummern geht es nicht; Quellen im Kopf der Datei). Gespeichert wird der **Name**, die Adresse wird beim Abspielen nachgeschlagen. Neue Sender dort ergänzen und die Version anheben.
- Sender: `ACT_STATION` im Controller (`_async_play_station`): Name → `play_media(url, "music")`; `media-source://radio_browser/…` → bei Sonos/Music Assistant unverändert an den Player (Sonos setzt `force_radio`, MA löst selbst auf), sonst selbst über `media_source.async_resolve_media`; `http(s)://…` direkt. Bei Sonos bekommen feste Sender und `http(s)`-Adressen den Vorsatz `x-rincon-mp3radio://` (`_stream_address()`), sonst lehnt Sonos Streams ohne Dateiendung mit „UPnP Error 714: Illegal MIME-Type“ ab; andere Player bekommen die Adresse unverändert. **Vorrang und Ersatz Quelle > Medium > Sender** (`_async_play_content()`: eine Kette; scheitert ein Schritt, folgt der nächste gesetzte, Warnung mit Eintrag, Player, Grund und Ersatz; `ACT_PLAY_CONTENT` ist ein Befehl je Szene mit allem Gesetzten; bei nicht-leerer `source_list` ohne die Quelle wird `select_source` gar nicht erst versucht; die Suche ist tolerant (`match_source()` in `helpers.py`: exakt, dann ohne Groß-/Kleinschreibung und mit zusammengefassten Leerzeichen, dann ohne Leer-/Sonderzeichen; mehrere Treffer in einer Stufe = kein Treffer, es wird nicht geraten; `select_source` bekommt den Namen aus der Liste); `_async_call()` gibt den Fehler zurück, `quiet` für Schritte der Kette; alle Schritte (`_async_play_media()`, `_async_play_station()`) geben `Exception | None` zurück) (Sonos-Favoriten und Music-Assistant-Bibliothek liefern Cover und Metadaten, direkte Streams oft nicht; in `build_commands()` per `elif`, im Start in `_async_start`; im Dialog stehen die Felder in dieser Reihenfolge). **Titel statt Adresse im Feld:** Die Oberfläche zeigt bei einer Auswahl mit freier Eingabe den gespeicherten *Wert*, nicht die Beschriftung. Deshalb ist der Wert der **Anzeigename** (`make_choices()`: eindeutig, bei Doppelten „Name (2)“; Beschriftung mit Vorsatz); beim Speichern legt der Options-Flow die Zuordnung Titel → Adresse in `station_uris` (Sender, Radio Browser) und `media_uris` (Medium, Music Assistant) in den Optionen an (`chosen_uris()`: aktuelle Liste, sonst die gespeicherte; Unbenutztes entfällt) und der Controller schlägt sie beim Abspielen nach (`_media_address()`, `_async_play_station()`). Feste Sender brauchen keine Zuordnung (`STATIONS`). Ältere Werte mit Adresse laufen weiter. Die Listen werden je Dialog einmal geladen (`_async_load_choices()`), damit Anzeige und Speichern dieselben Nummern kennen. `async_radio_browser_options()` / `async_library_options()` liefern Rohdaten `{value: Adresse, prefix, title}`. `async_radio_browser_options()` (nur lesend, `media_source.async_browse_media` für `local` und `popular`, 10 s, 1 h im Speicher, Fehler → `[]`) in `helpers.py`. Ältere gespeicherte Adressen zeigt der Options-Flow beim Öffnen als Titel (Rückwärtssuche in `Choices.uris`); die frühere Titelzeile oben im Dialog entfiel.
- `helpers.py`: `player_integration_name()` / `describe_player()` (Anzeigename der Integration über `async_get_integration`, Markdown-Liste `player_info` mit Vorsätzen Name/Integration/Bereich/Entität in Bestätigung, Optionen und „Neu konfigurieren“), `player_kind()` (Sonos/Music Assistant über die Plattform der Entität im Entity-Registry), `player_area_name()` (Bereich
  der Entität, sonst ihres Geräts; wird als `suggested_area` nur beim Anlegen des Geräts genutzt), `drop_unused_fields()`, `async_library_options()` (Playlists und Radiosender des Music-Assistant-Players über `async_browse_media`
  des Entity-Objekts, nur lesend, 10 s Zeitlimit, bei Fehlern `[]` → Textfeld; im Options-Flow nur bei Music Assistant).
  Der Options-Flow blendet je Typ Quelle (Sonos) oder Medium/Typ (Music Assistant) aus; bei „Neu konfigurieren“ werden unpassende Felder entfernt.
- **Gruppe beim Start verlassen** (`start_ungroup`, Haken in der Wiedergabeoption): `_async_ungroup()` ruft `media_player.unjoin`, wenn `group_members` andere Player enthält; in `_async_start` (nur wenn der Player nicht spielt) und in Szenen als eigener Befehl `ACT_UNGROUP` vor Lautstärke und Inhalt (nur wenn die Szene etwas setzt); Fehler → Warnung, Start läuft weiter.
- **Szenen: Umschalten und Gruppe je Szene** (`scene_N_toggle`, `scene_N_ungroup`): Mit Umschalten wird aus den Schritten (Gruppe lösen, Lautstärke, Inhalt) auf der 1-Bit-Adresse ein Befehl `ACT_SCENE_TOGGLE` (`K_STEPS`); spielt der Player und ist `_active_scene` (gesetzt von `ACT_PLAY_CONTENT` mit `K_SCENE_NO`, zurückgesetzt in `_async_start`) diese Szene, pausiert er, sonst laufen die Schritte. Die Szenenadresse (17.001) schaltet nie um. Gruppe lösen je Szene gilt zusätzlich (ODER) zum globalen Haken.
- **Umschalten-Auslöser** (`toggle_trigger`: `on` Standard / `any`): bei `any` reagieren `addr_toggle` und Szenen mit Umschalten auf 1 und 0; die
  feste „0 = Pause“ der Szenenadresse entfällt dann für diese Szene. Zufall/Wiederholen (`addr_shuffle`, `addr_repeat`) folgen dem Wert wie Stumm.
- **Nächster Titel** (`status_next_title`): `_async_refresh_next_title()` fragt `sonos.get_queue` / `music_assistant.get_queue` nur bei belegtem Feld und
  geändertem Schlüssel (Titel, Inhalt, Position, Zufall, Wiederholen). Sonos: nur wenn der Eintrag an `queue_position` zum laufenden Titel passt (bei
  Radio bleibt eine alte Warteschlange stehen), bei Zufall nichts. Kein Wert = Ruhetext.
- **Fehlersuche / Protokoll** (`controller.py`): Debug je Telegramm (`_async_run_command`: nicht lesbar, Bedingung nicht erfüllt, Befehl + Playerzustand), je Dienstaufruf (`_async_call`) und je erfolgreichem Schritt der Kette. Nach einem Start (`_started`, gesetzt in `_async_start`, `ACT_SCENE_TOGGLE`, `ACT_PLAY_CONTENT`) prüft `_schedule_start_check()` nach `START_CHECK_SECONDS` (15 s), ob der Player spielt; sonst eine Warnung mit Adresse, Aktion, Playerzustand und `_last_content`. Ein neuer Befehl bricht die Prüfung ab (`_cancel_start_check`), ebenso `async_stop`.
- **Pause-Befehl** (`pause_mode`: `auto` Standard / `pause` / `stop`, `_pause_mode()`, `_is_live_stream()`): `auto` stoppt, wenn der Player keine `media_duration` meldet (Livestream), sonst pausiert er. Der Stopp-Befehl stoppt immer. Der ältere Haken `stop_instead_of_pause` gilt weiter, solange `pause_mode` fehlt (True → stop, False → pause); beim Speichern der Optionen entfällt er. **Übersetzungen:** in de und en müssen dieselben `{Platzhalter}` stehen (Test `test_same_placeholders`), sonst meldet Home Assistant einen Fehler.
- `knx_codec.py`: reine Funktionen (Gruppenadressen normalisieren, DPT 1/3/5/16/17 dekodieren) – ohne HA-Abhängigkeit.
- `knx_project.py`: liest die Gruppenadressen des importierten ETS-Projekts nur zur Auswahl im Dialog.
- `config_flow.py`: Einrichtung in zwei Schritten: `user` = Entitätsauswahl (die Suche der HA-Oberfläche durchsucht Entitäts-, Geräte- und **Bereichsnamen**, nicht aber die Integration; bereits eingerichtete Player stehen in `exclude_entities`, nie `None` übergeben; ein ausgeschlossener Player wird schon vom Schema abgelehnt), dann `confirm` = Bestätigung mit `describe_player()` (Name · Integration · Bereich · Entity-ID), erst dort wird angelegt; **kein Namensfeld** beim Anlegen (sonst setzt die Oberfläche den Cursor dorthin), der Titel ist der Name des Players, ändern über „Neu konfigurieren“, `async_step_reconfigure` (Player/Name wechseln, Optionen bleiben, `unique_id` folgt dem Player, der Update-Listener lädt neu), Options-Flow mit Abschnitten (`section()`), Prüfung
  (`invalid_address`, `scene_no_trigger`), `clean_options()` entfernt leere Felder.
- Entitäten: `switch.py` (KNX-Steuerung aktiv), `sensor.py` (letzter Befehl), Basis in `entity.py`
  (Spiegel des Controllers über ein Dispatcher-Signal).
- Übersetzungen `translations/de.json` und `en.json` müssen dieselbe Struktur haben.

## Feste Arbeitsanweisungen

- **Vor jeder inhaltlichen Umsetzung zuerst eine kurze Zusammenfassung im
  Chat (betroffene Dateien, neue Optionen/Entitäten, Verhaltensänderung,
  getroffene Annahmen) posten und auf Bestätigung warten.**
- Nach Bestätigung: Branch → Commit → Push → PR → CI (hassfest, HACS,
  pytest) abwarten → Squash-Merge → Feature-Branch auf `main` zurücksetzen,
  ohne erneut nachzufragen.
- `manifest.json` `version` bei **jeder** Änderung anheben (SemVer); der
  Workflow `auto-release.yml` erstellt daraus Tag + Release.

## Arbeitsweise

- Tests: `pip install pytest-homeassistant-custom-component && pytest`. CI: hassfest, HACS, pytest.
- Icon: `brand/` und `custom_components/knx_media_player/brand/` (gleiche Dateien, wie in `ha_housekeeper`): `icon.png` 256×256,
  `icon@2x.png` 512×512, `logo.png` 256×256, `logo@2x.png` 512×512. Weißes Quadrat mit grauem Rand, blaues Play-Dreieck, drei
  Schallwellen (Grün, Grau, Blau). Farben aus dem KNX-Logo (Grün `#0CB14B`, Grau `#8E979D`, Blau `#006BB6`), aber bewusst kein
  KNX-Logo oder -Schriftzug (Marke der KNX Association). **Das Design nicht ohne Rückfrage ändern.**
- README im Aufbau von `ha_housekeeper`: Badges, Funktionen, Installation, Bedienung, Abschnitte mit Entitäten und Hinweisen.
  **Ohne** H1-Titel sowie ohne Release- und Home-Assistant-Badge: HACS zeigt Titel, Version und die benötigte HA-Version selbst über der README an (sonst doppelt).
