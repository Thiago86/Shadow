# Shadow - Sekiro: Shadows Die Twice (Android Recomp)

[English](#english) | [Portugues](#portugues)

---

## English

### What is this?

Shadow is an unofficial native recompilation (recomp) of **Sekiro: Shadows Die Twice** for Android. It takes the original PC game and translates it from x86 to ARM64, allowing it to run natively on Android phones — no emulation, no streaming.

The original port was removed from GitHub. This project preserves and improves upon that work.

### What does the recomp do?

- Translates the entire PC game binary (x86) to ARM64 machine code
- Wraps it in an Android NativeActivity that interfaces with Vulkan for rendering
- Adds a custom launcher with parallax artwork in Portuguese, Spanish and English
- Saves a log to `Documents/SekiroNative`
- Removes test/debug messages from the original port

### Requirements

**Phone:**
- Android 10 or higher (API 29)
- ARM64 processor (aarch64)
- **Snapdragon (Adreno GPU) ONLY** — MediaTek Dimensity, Google Tensor, Samsung Exynos and Mali/Immortalis GPUs are NOT supported
- Vulkan 1.1 support
- At least 4GB RAM recommended

**Game files:**
- You need a copy of **Sekiro: Shadows Die Twice - Game of the Year Edition** (Steam version, last update 1.06, `sekiro.exe` of 68,005,144 bytes)
- The game files must be in `/storage/emulated/0/Sekiro`

### How to install

1. Build the APK (see below) and install it
2. Copy your PC game folder to `/storage/emulated/0/Sekiro`
3. Open the app and press JOGAR

### Tested device

- **Samsung Galaxy S25 Ultra** (Snapdragon 8 Elite, 12GB RAM) — **TESTED**

### Compatible devices (not tested)

The following devices have Snapdragon processors with Adreno GPU and should be compatible, but have NOT been tested. Performance may vary.

**Recommended (Snapdragon 888 or higher):**

| Brand | Model | Chipset | GPU |
|-------|-------|---------|-----|
| Samsung | Galaxy S25 Ultra / S25+ / S25 | Snapdragon 8 Elite | Adreno 830 |
| Samsung | Galaxy S24 Ultra | Snapdragon 8 Gen 3 | Adreno 750 |
| Samsung | Galaxy S23 Ultra / S23+ / S23 | Snapdragon 8 Gen 2 | Adreno 740 |
| Samsung | Galaxy S22 Ultra / S22+ / S22 | Snapdragon 8 Gen 1 | Adreno 730 |
| Samsung | Galaxy S21 Ultra / S21+ / S21 (Snapdragon) | Snapdragon 888 | Adreno 660 |
| Samsung | Galaxy Z Fold 6 / Z Flip 6 | Snapdragon 8 Gen 3 | Adreno 750 |
| Samsung | Galaxy Z Fold 5 / Z Flip 5 | Snapdragon 8 Gen 2 | Adreno 740 |
| OnePlus | 13 | Snapdragon 8 Elite | Adreno 830 |
| OnePlus | 12 | Snapdragon 8 Gen 3 | Adreno 750 |
| OnePlus | 11 | Snapdragon 8 Gen 2 | Adreno 740 |
| Xiaomi | 15 / 15 Pro | Snapdragon 8 Elite | Adreno 830 |
| Xiaomi | 14 / 14 Pro | Snapdragon 8 Gen 3 | Adreno 750 |
| Xiaomi | 13 / 13 Pro | Snapdragon 8 Gen 2 | Adreno 740 |
| Xiaomi | Poco F7 Pro | Snapdragon 8 Gen 3 | Adreno 750 |
| Xiaomi | Poco F6 Pro | Snapdragon 8 Gen 2 | Adreno 740 |
| Asus | ROG Phone 9 | Snapdragon 8 Elite | Adreno 830 |
| Asus | ROG Phone 8 / 8 Pro | Snapdragon 8 Gen 3 | Adreno 750 |
| Asus | ROG Phone 7 / 7 Ultimate | Snapdragon 8 Gen 2 | Adreno 740 |
| Nubia | RedMagic 10 Pro | Snapdragon 8 Elite | Adreno 830 |
| Nubia | RedMagic 9 Pro | Snapdragon 8 Gen 3 | Adreno 750 |
| Motorola | Edge 50 Ultra | Snapdragon 8s Gen 3 | Adreno 735 |
| Sony | Xperia 1 VI | Snapdragon 8 Gen 3 | Adreno 750 |

**May work (Snapdragon 855–870, lower performance expected):**

| Brand | Model | Chipset | GPU |
|-------|-------|---------|-----|
| Samsung | Galaxy S20 Ultra / S20+ / S20 (Snapdragon) | Snapdragon 865 | Adreno 650 |
| Samsung | Galaxy S10+ / S10 / S10e (Snapdragon) | Snapdragon 855 | Adreno 640 |
| Samsung | Galaxy Note 20 Ultra (Snapdragon) | Snapdragon 865+ | Adreno 650 |
| Samsung | Galaxy Note 10+ (Snapdragon) | Snapdragon 855 | Adreno 640 |
| OnePlus | 9 / 9 Pro | Snapdragon 888 | Adreno 660 |
| OnePlus | 8 / 8 Pro | Snapdragon 865 | Adreno 650 |
| OnePlus | 7T / 7 Pro | Snapdragon 855+ | Adreno 640 |
| Xiaomi | Poco F3 | Snapdragon 870 | Adreno 650 |
| Xiaomi | Poco F2 Pro | Snapdragon 865 | Adreno 650 |
| Asus | ROG Phone 5 / 5s | Snapdragon 888 / 888+ | Adreno 660 |
| Asus | ROG Phone 3 | Snapdragon 865+ | Adreno 650 |

> **WARNING:** Samsung Galaxy phones sold OUTSIDE the USA may use Exynos processors instead of Snapdragon. Check your phone's processor in Settings > About Phone before installing. Exynos is NOT compatible.

### Current status

This is a **test version (v0.1)**. It may contain bugs and is provided as-is for testing purposes.

### Project structure

```
Shadow/
  app/
    AndroidManifest.xml     - App manifest
    apktool.yml             - apktool config
    java/                   - Game activity (Java)
    assets/launcher/        - Font (artwork not included: bg.jpg, hero.png, fg.png)
  scripts/
    build.py                - APK build script
    patch_so.py             - Patches the native library (runs relax.py and pacing.py)
    relax.py                - Removes memory-order waits the translated code does not need
    pacing.py               - Compiles native/ and hooks it into the library
    build_perf.py           - Compiles the sampling profiler that writes to the log
    phone.py, *test.py      - Tests that run the patched library in an ARM64 emulator
    *test.c                 - Tests that run parts of the added code on a PC
  native/                   - C and assembly code added to the library
  icons/
    sekiro_icon.png         - App icon (512x512)
```

### How to build

**Prerequisites:**
- Java JDK 11+
- dx (`dalvik-exchange`) + `android.jar`
- [apktool](https://ibotpeaches.github.io/Apktool/) v2.7+
- Android SDK Build Tools (apksigner)
- Python 3.9+ with numpy
- clang and lld (LLVM 18)

**Steps:**

1. Decompile the original APK:
   ```bash
   apktool d SekiroOriginal.apk -o apk_decompiled
   ```

2. Copy modified files:
   ```bash
   rm -rf apk_decompiled/smali
   cp -r app/assets apk_decompiled/
   cp app/AndroidManifest.xml apk_decompiled/
   ```

3. Compile the Java code:
   ```bash
   ANDROID_JAR=/path/android.jar scripts/compile_java.sh apk_decompiled
   ```

4. Patch the native library:
   ```bash
   python3 scripts/patch_so.py apk_decompiled/lib/arm64-v8a/libsekiro.so
   python3 scripts/build_perf.py apk_decompiled
   ```

5. Build the APK:
   ```bash
   python3 scripts/build.py apk_decompiled SekiroNative.apk
   ```
   Add `--xiaomi` to also get `SekiroNative_Xiaomi.apk`. Xiaomi, Redmi and POCO phones are known to
   limit the processor by the app's internal name; that APK carries the name of a benchmark app and
   is otherwise the same. It installs next to the normal one and uses the same game folder and saves.

### Technical notes

- The `.so` file must be page-aligned (4096 bytes) in the ZIP for `mmap()` to work
- Standard `zipalign` corrupts this APK — the build script handles alignment manually
- APK uses v3 signature scheme (minSdkVersion 29)

### License

This project is for educational and preservation purposes only.
Sekiro: Shadows Die Twice is property of FromSoftware / Activision.

---

## Portugues

### O que e isso?

Shadow e uma recompilacao nativa (recomp) nao oficial de **Sekiro: Shadows Die Twice** para Android. Ele pega o jogo original de PC e traduz de x86 para ARM64, permitindo rodar nativamente em celulares Android — sem emulacao, sem streaming.

O port original foi removido do GitHub. Este projeto preserva e melhora esse trabalho.

### O que a recomp faz?

- Traduz todo o binario do jogo de PC (x86) para codigo de maquina ARM64
- Encapsula em uma NativeActivity Android que usa Vulkan para renderizacao
- Adiciona um launcher customizado com arte em parallax, em portugues, espanhol e ingles
- Salva um log em `Documentos/SekiroNative`
- Remove mensagens de teste/debug do port original

### Requisitos

**Celular:**
- Android 10 ou superior (API 29)
- Processador ARM64 (aarch64)
- **Somente Snapdragon (GPU Adreno)** — MediaTek Dimensity, Google Tensor, Samsung Exynos e GPUs Mali/Immortalis NAO sao suportados
- Suporte a Vulkan 1.1
- Minimo 4GB de RAM recomendado

**Arquivos do jogo:**
- Voce precisa de uma copia do **Sekiro: Shadows Die Twice - Game of the Year Edition** (versao Steam, ultima atualizacao 1.06, `sekiro.exe` de 68.005.144 bytes)
- Os arquivos do jogo devem ficar em `/storage/emulated/0/Sekiro`

### Como instalar

1. Compile o APK (veja abaixo) e instale
2. Copie a pasta do jogo de PC para `/storage/emulated/0/Sekiro`
3. Abra o app e aperte JOGAR

### Dispositivo testado

- **Samsung Galaxy S25 Ultra** (Snapdragon 8 Elite, 12GB RAM) — **TESTADO**

### Dispositivos compativeis (nao testados)

Os seguintes dispositivos possuem processadores Snapdragon com GPU Adreno e devem ser compativeis, mas NAO foram testados. O desempenho pode variar.

**Recomendados (Snapdragon 888 ou superior):**

| Marca | Modelo | Chipset | GPU |
|-------|--------|---------|-----|
| Samsung | Galaxy S25 Ultra / S25+ / S25 | Snapdragon 8 Elite | Adreno 830 |
| Samsung | Galaxy S24 Ultra | Snapdragon 8 Gen 3 | Adreno 750 |
| Samsung | Galaxy S23 Ultra / S23+ / S23 | Snapdragon 8 Gen 2 | Adreno 740 |
| Samsung | Galaxy S22 Ultra / S22+ / S22 | Snapdragon 8 Gen 1 | Adreno 730 |
| Samsung | Galaxy S21 Ultra / S21+ / S21 (Snapdragon) | Snapdragon 888 | Adreno 660 |
| Samsung | Galaxy Z Fold 6 / Z Flip 6 | Snapdragon 8 Gen 3 | Adreno 750 |
| Samsung | Galaxy Z Fold 5 / Z Flip 5 | Snapdragon 8 Gen 2 | Adreno 740 |
| OnePlus | 13 | Snapdragon 8 Elite | Adreno 830 |
| OnePlus | 12 | Snapdragon 8 Gen 3 | Adreno 750 |
| OnePlus | 11 | Snapdragon 8 Gen 2 | Adreno 740 |
| Xiaomi | 15 / 15 Pro | Snapdragon 8 Elite | Adreno 830 |
| Xiaomi | 14 / 14 Pro | Snapdragon 8 Gen 3 | Adreno 750 |
| Xiaomi | 13 / 13 Pro | Snapdragon 8 Gen 2 | Adreno 740 |
| Xiaomi | Poco F7 Pro | Snapdragon 8 Gen 3 | Adreno 750 |
| Xiaomi | Poco F6 Pro | Snapdragon 8 Gen 2 | Adreno 740 |
| Asus | ROG Phone 9 | Snapdragon 8 Elite | Adreno 830 |
| Asus | ROG Phone 8 / 8 Pro | Snapdragon 8 Gen 3 | Adreno 750 |
| Asus | ROG Phone 7 / 7 Ultimate | Snapdragon 8 Gen 2 | Adreno 740 |
| Nubia | RedMagic 10 Pro | Snapdragon 8 Elite | Adreno 830 |
| Nubia | RedMagic 9 Pro | Snapdragon 8 Gen 3 | Adreno 750 |
| Motorola | Edge 50 Ultra | Snapdragon 8s Gen 3 | Adreno 735 |
| Sony | Xperia 1 VI | Snapdragon 8 Gen 3 | Adreno 750 |

**Pode funcionar (Snapdragon 855–870, desempenho inferior esperado):**

| Marca | Modelo | Chipset | GPU |
|-------|--------|---------|-----|
| Samsung | Galaxy S20 Ultra / S20+ / S20 (Snapdragon) | Snapdragon 865 | Adreno 650 |
| Samsung | Galaxy S10+ / S10 / S10e (Snapdragon) | Snapdragon 855 | Adreno 640 |
| Samsung | Galaxy Note 20 Ultra (Snapdragon) | Snapdragon 865+ | Adreno 650 |
| Samsung | Galaxy Note 10+ (Snapdragon) | Snapdragon 855 | Adreno 640 |
| OnePlus | 9 / 9 Pro | Snapdragon 888 | Adreno 660 |
| OnePlus | 8 / 8 Pro | Snapdragon 865 | Adreno 650 |
| OnePlus | 7T / 7 Pro | Snapdragon 855+ | Adreno 640 |
| Xiaomi | Poco F3 | Snapdragon 870 | Adreno 650 |
| Xiaomi | Poco F2 Pro | Snapdragon 865 | Adreno 650 |
| Asus | ROG Phone 5 / 5s | Snapdragon 888 / 888+ | Adreno 660 |
| Asus | ROG Phone 3 | Snapdragon 865+ | Adreno 650 |

> **ATENCAO:** Celulares Samsung vendidos FORA dos EUA podem usar processadores Exynos em vez de Snapdragon. Verifique o processador do seu celular em Configuracoes > Sobre o telefone antes de instalar. Exynos NAO e compativel.

### Status atual

Esta e uma **versao de teste (v0.1)**. Pode conter bugs e e fornecida como esta para fins de teste.

### Estrutura do projeto

```
Shadow/
  app/
    AndroidManifest.xml     - Manifesto do app
    apktool.yml             - Configuracao do apktool
    java/                   - Activity do jogo (Java)
    assets/launcher/        - Fonte (arte nao incluida: bg.jpg, hero.png, fg.png)
  scripts/
    build.py                - Script de build do APK
    patch_so.py             - Modifica a biblioteca nativa (executa relax.py e pacing.py)
    relax.py                - Remove esperas de memória que o código traduzido não precisa
    pacing.py               - Compila native/ e liga esse código à biblioteca
    build_perf.py           - Compila o medidor de desempenho que grava no log
    phone.py, *test.py      - Testes que rodam a biblioteca modificada em um emulador ARM64
    *test.c                 - Testes que rodam partes do código acrescentado em um PC
  native/                   - Código C e assembly acrescentado à biblioteca
  icons/
    sekiro_icon.png         - Icone do app (512x512)
```

### Como compilar

**Pre-requisitos:**
- Java JDK 11+
- dx (`dalvik-exchange`) + `android.jar`
- [apktool](https://ibotpeaches.github.io/Apktool/) v2.7+
- Android SDK Build Tools (apksigner)
- Python 3.9+ with numpy
- clang and lld (LLVM 18)

**Passos:**

1. Descompile o APK original:
   ```bash
   apktool d SekiroOriginal.apk -o apk_decompiled
   ```

2. Copie os arquivos modificados:
   ```bash
   rm -rf apk_decompiled/smali
   cp -r app/assets apk_decompiled/
   cp app/AndroidManifest.xml apk_decompiled/
   ```

3. Compile o codigo Java:
   ```bash
   ANDROID_JAR=/caminho/android.jar scripts/compile_java.sh apk_decompiled
   ```

4. Aplique os patches na biblioteca nativa:
   ```bash
   python3 scripts/patch_so.py apk_decompiled/lib/arm64-v8a/libsekiro.so
   python3 scripts/build_perf.py apk_decompiled
   ```

5. Compile o APK:
   ```bash
   python3 scripts/build.py apk_decompiled SekiroNative.apk
   ```
   Com `--xiaomi` sai também o `SekiroNative_Xiaomi.apk`. Celulares Xiaomi, Redmi e POCO são
   conhecidos por limitar o processador conforme o nome interno do app; esse APK leva o nome de um app
   de benchmark e no resto é igual. Ele instala ao lado do normal e usa a mesma pasta do jogo e os
   mesmos saves.

### Notas tecnicas

- O arquivo `.so` deve estar alinhado a paginas de 4096 bytes no ZIP para o `mmap()` funcionar
- O `zipalign` padrao corrompe este APK — o script de build faz o alinhamento manualmente
- O APK usa assinatura v3 (minSdkVersion 29)

### Licenca

Este projeto e apenas para fins educacionais e de preservacao.
Sekiro: Shadows Die Twice e propriedade da FromSoftware / Activision.
