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
- Adds a custom launcher with folder selection for game files
- Removes test/debug messages from the original port

### Requirements

**Phone:**
- Android 10 or higher (API 29)
- ARM64 processor (aarch64)
- **Snapdragon (Adreno GPU) ONLY** — MediaTek Dimensity, Google Tensor, Samsung Exynos and Mali/Immortalis GPUs are NOT supported
- Vulkan 1.1 support
- At least 4GB RAM recommended

**Game files:**
- You need a copy of **Sekiro: Shadows Die Twice - Game of the Year Edition** (PC version, Steam or other platform)
- The game files must be placed in `/storage/emulated/0/Sekiro` or selected through the in-app folder picker

### How to install

1. Download the APK from [Releases](https://github.com/Thiago86/Shadow/releases)
2. Install the APK on your phone
3. Copy your PC game files (the full Sekiro game folder) to your phone's internal storage
4. Open the app, select the game folder, and press PLAY

### Current status

This is a **test version (v0.1)**. It may contain bugs and is provided as-is for testing purposes.

### Project structure

```
Shadow/
  app/
    AndroidManifest.xml     - App manifest
    apktool.yml             - apktool config
    smali/                  - Smali bytecode (Android)
      LauncherActivity.smali
      LauncherActivity$PlayClickListener.smali
      LauncherActivity$FolderClickListener.smali
  scripts/
    build.py                - APK build script
    patch_so.py             - ARM64 binary patching script
  icons/
    sekiro_icon.png         - App icon (512x512)
```

### How to build

**Prerequisites:**
- Java JDK 11+
- [apktool](https://ibotpeaches.github.io/Apktool/) v2.7+
- Android SDK Build Tools (apksigner)
- Python 3.6+

**Steps:**

1. Decompile the original APK:
   ```bash
   apktool d SekiroOriginal.apk -o apk_decompiled
   ```

2. Copy modified files:
   ```bash
   cp app/smali/*.smali apk_decompiled/smali/com/sekironative/port/
   cp app/AndroidManifest.xml apk_decompiled/
   ```

3. Patch the native library:
   ```bash
   python3 scripts/patch_so.py apk_decompiled/lib/arm64-v8a/libsekiro.so
   ```

4. Build the APK:
   ```bash
   python3 scripts/build.py apk_decompiled SekiroNative.apk
   ```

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
- Adiciona um launcher customizado com selecao de pasta dos arquivos do jogo
- Remove mensagens de teste/debug do port original

### Requisitos

**Celular:**
- Android 10 ou superior (API 29)
- Processador ARM64 (aarch64)
- **Somente Snapdragon (GPU Adreno)** — MediaTek Dimensity, Google Tensor, Samsung Exynos e GPUs Mali/Immortalis NAO sao suportados
- Suporte a Vulkan 1.1
- Minimo 4GB de RAM recomendado

**Arquivos do jogo:**
- Voce precisa de uma copia do **Sekiro: Shadows Die Twice - Game of the Year Edition** (versao de PC, Steam ou outra plataforma)
- Os arquivos do jogo devem ser colocados em `/storage/emulated/0/Sekiro` ou selecionados pelo seletor de pasta do app

### Como instalar

1. Baixe o APK em [Releases](https://github.com/Thiago86/Shadow/releases)
2. Instale o APK no celular
3. Copie os arquivos do jogo de PC (a pasta completa do Sekiro) para o armazenamento interno do celular
4. Abra o app, selecione a pasta do jogo e aperte JOGAR

### Status atual

Esta e uma **versao de teste (v0.1)**. Pode conter bugs e e fornecida como esta para fins de teste.

### Estrutura do projeto

```
Shadow/
  app/
    AndroidManifest.xml     - Manifesto do app
    apktool.yml             - Configuracao do apktool
    smali/                  - Codigo smali (bytecode Android)
      LauncherActivity.smali
      LauncherActivity$PlayClickListener.smali
      LauncherActivity$FolderClickListener.smali
  scripts/
    build.py                - Script de build do APK
    patch_so.py             - Script de patch do binario ARM64
  icons/
    sekiro_icon.png         - Icone do app (512x512)
```

### Como compilar

**Pre-requisitos:**
- Java JDK 11+
- [apktool](https://ibotpeaches.github.io/Apktool/) v2.7+
- Android SDK Build Tools (apksigner)
- Python 3.6+

**Passos:**

1. Descompile o APK original:
   ```bash
   apktool d SekiroOriginal.apk -o apk_decompiled
   ```

2. Copie os arquivos modificados:
   ```bash
   cp app/smali/*.smali apk_decompiled/smali/com/sekironative/port/
   cp app/AndroidManifest.xml apk_decompiled/
   ```

3. Aplique os patches na biblioteca nativa:
   ```bash
   python3 scripts/patch_so.py apk_decompiled/lib/arm64-v8a/libsekiro.so
   ```

4. Compile o APK:
   ```bash
   python3 scripts/build.py apk_decompiled SekiroNative.apk
   ```

### Notas tecnicas

- O arquivo `.so` deve estar alinhado a paginas de 4096 bytes no ZIP para o `mmap()` funcionar
- O `zipalign` padrao corrompe este APK — o script de build faz o alinhamento manualmente
- O APK usa assinatura v3 (minSdkVersion 29)

### Licenca

Este projeto e apenas para fins educacionais e de preservacao.
Sekiro: Shadows Die Twice e propriedade da FromSoftware / Activision.
