# Dead Estate — Android (`arm64-v8a`)

> **English:** [README.md](README.md)

Ein inoffizieller Clean-Room-Android-Port (`arm64-v8a`) mit On-Device-Lazy-JIT für die PC-Version von ***Dead Estate*** (Milkbar Lads / 2 Left Thumbs, GameMaker Studio 2 Win64, v`1.7.8`).

> [!IMPORTANT]
> **Bring Your Own Game (BYOG):** Dieses Repository und die **Lazy-JIT**-APK enthalten **keinerlei urheberrechtlich geschützte Spieldateien, Assets oder Spielcode**. Du benötigst deine eigene legale PC-Version von *Dead Estate* und importierst deren Dateien (`Dead Estate.exe`, `data.win`, `audiogroup1.dat`, `audiogroup2.dat`) direkt auf deinem Android-Gerät.

<p align="center">
  <img src="docs/shot_main_menu.jpg" alt="Dead Estate Hauptmenü (v1.7.8)" width="48%" />
  <img src="docs/shot_char_select.jpg" alt="Dead Estate Charakterauswahl (Jeff)" width="48%" />
</p>
<p align="center">
  <img src="docs/shot_gameplay_hud.jpg" alt="Dead Estate Gameplay mit nativem XInput-HUD" width="48%" />
  <img src="docs/shot_gameplay_combat.jpg" alt="Dead Estate Live-Gameplay & zerstörbare Objekte" width="48%" />
</p>

---

## Schnellstart

1. Lade **`DeadEstate-Android-Lazy-0.1.0.apk`** (~3,8 MiB) von [**GitHub Releases**](https://github.com/zwaetschge/dead-estate-android/releases/latest) herunter und installiere sie auf einem Android-10+-Gerät (`arm64-v8a`, Vulkan 1.1+).
2. Öffne **Dead Estate** (der Launcher folgt automatisch der Android-Systemsprache: Deutsch oder Englisch) und importiere deinen PC-Ordner von *Dead Estate* (`Dead Estate.exe`, `data.win`, `audiogroup1.dat`, `audiogroup2.dat`, ca. 500–800 MB) über **Ordner wählen**, **Datenpaket (ZIP)** oder USB-Kopie nach:
   ```text
   Android/data/ch.plum.deadestate/files/game/
   ```
3. Tippe auf **Spielen**. Beim ersten Start kompiliert der Cranelift-ARM64-JIT die benötigten x86-64-Funktionen in einen dauerhaften Cache (`files/user/jit_cache/`). Alle weiteren Starts laden den Cache nahezu verzögerungsfrei.

---

## Steuerung & Features

- **Grafik**: Direct3D 11 → DXVK Native 1.9.2b → Vulkan (`ANativeWindow`), gestochen scharfe Pixel-Art mit automatischer Mobil-GPU-Konfiguration (`d3d11.disableMsaa = True`, `d3d11.relaxedBarriers = True`).
- **Vulkan-Treiber-Auswahl**: `Auto | System | Eigener (<Treiber>)` im Launcher. Ein Treiberpaket (Adrenotools-`.zip` mit `meta.json` + `.so`, oder eine einzelne ARM64-`.so`) wird über den System-Dateidialog importiert, ins app-interne `drivers/`-Verzeichnis entpackt und lässt sich mit einem Tipp wieder entfernen. Ein Treiber, der keine Vulkan-Instanz erzeugen kann, wird geloggt und der Port fällt auf den System-Treiber zurück statt abzustürzen (`runtime/src/vk_driver.c`, DXVK-Einstiegspunkt-Umleitung in `gfx/dxvk/prepare.py`). Hilft bei Adreno-6xx/7xx-Geräten, deren Stock-Treiber Dead Estates D3D11-Pfad falsch rendert.
- **Diagnose**: **Log kopieren** legt einen 6-zeiligen Kopf (APK/JIT, Gerät, GPU, aktiver Vulkan-Treiber + Pfad, Renderauflösung, Spielverzeichnis) plus den gefilterten `runtime.log`-Schwanz in die Zwischenablage; dieselbe Treiberzeile ist der erste Eintrag in `files/user/runtime.log`. **Log für GitHub exportieren** speichert denselben Bericht — vollständiges gefiltertes Log, ohne Längenlimit — als `deadestate-log-<Zeitstempel>.txt` über den System-Dateidialog (SAF, keine Speicherberechtigung), direkt zum Anhängen an ein GitHub-Issue.
- **Audio**: GameMaker Studio 2 OpenAL Soft → WASAPI → SDL3-Stereo-Audio ohne Aussetzer (`0 of 1000 blocks short`).
- **Twin-Stick-Steuerung**:
  - **Hardware-Controller**: Bluetooth-/USB-Gamepads direkt über SDL3 → XInput mit voller 360°-Zielsteuerung.
  - **On-Screen-Twin-Stick-Overlay**: Linker Stick zum Bewegen, rechter Stick zum Zielen mit optionalem Auto-Feuer (`RT` ab 35 % Ausschlag), eigene Tasten für Feuer/Sprung/Waffenwechsel/Aktion/Karte/Menü sowie Steuerkreuz für Menüs.
- **Spielstände**: Werden unter `Android/data/ch.plum.deadestate/files/user/C/Users/Player/AppData/Local/Dead_Estate/` gespeichert.

## Selbst bauen

```sh
./build.sh --lazy
# Ausgabe: out/DeadEstate-Android-Lazy-<version>.apk   (Cranelift-JIT auf dem Gerät)
```

`./build.sh` baut beim ersten Aufruf das Docker-Image; ein frischer Clone braucht nur Docker (plus
durchgereichte Variablen wie `JOBS=…` oder `DEADESTATE_KEYSTORE…` für einen eigenen Release-Key). Auf
Windows im Repository-Verzeichnis Git Bash oder WSL2 verwenden.

### Self-Build AOT (geernteter ARM64-Code-Cache)

Die fertige APK übersetzt den Gast-Code auf dem Gerät. Wer das überspringen will (schwache/mittlere
SoCs, sofortiger Erststart), backt einen einmal auf dem eigenen Gerät erzeugten Cache in die eigene APK:

1. Lazy-APK installieren, eigene Spielkopie importieren und eine Weile spielen (der JIT-Cache wächst;
   die Größe steht im Launcher).
2. Launcher → **AOT-Cache exportieren (für Self-Build)** → `dejit-v1-aarch64-<hash>.bin` auf Handy oder
   PC speichern.
3. Eigene APK mit diesem Cache bauen:

```sh
./build.sh --aot dejit-v1-aarch64-<hash>.bin
# Ausgabe: out/DeadEstate-Android-AOT-<version>.apk
```

Der Cache landet in `assets/jit_cache/` und wird beim ersten Start nach `files/user/jit_cache/`
installiert. Er ist Maschinencode aus **deiner** Spielkopie, kommt deshalb nie ins Repository
(`.gitignore`, `audit-clean-tree.py` überspringt das Verzeichnis) und ist **nicht** in
veröffentlichten APKs enthalten — nur in deinem eigenen Build. Passt der Cache nicht zu deiner
`Dead Estate.exe`, ignoriert ihn die Runtime, und der Lazy-JIT übersetzt weiterhin jede Funktion, die
im geernteten Cache fehlt — eine AOT-APK verliert also nie Kompatibilität.

## Lizenz & Rechtliches

Der Code in diesem Repository steht unter der **MIT-Lizenz** ([LICENSE](LICENSE)). Drittanbieter-Komponenten sind in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) aufgeführt. *Dead Estate* ist © Milkbar Lads / 2 Left Thumbs.
