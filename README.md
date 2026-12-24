# SekiroNative

Port nativo de Sekiro: Shadows Die Twice para Android (ARM64).

Baseado no port original que foi removido do GitHub. Esta versao inclui melhorias e correcoes.

## Modificacoes

- **Icone personalizado** - Novo icone com logo do Sekiro
- **Launcher customizado** - Tela inicial com botoes para selecionar pasta do jogo e jogar
- **Menu de cheats in-game** - Botao flutuante "CHEATS" durante o gameplay com toggles:
  - Vida Infinita (HP)
  - Postura Infinita
  - Ataque Mortal (One Hit Kill)
  - Sen Infinito (Dinheiro)
  - Itens Infinitos
  - Pontos de Habilidade
  - Sem Dragonrot
  - Ressurreicao Infinita
- **Tela de teste removida** - Disclaimer, TEST BUILD watermark e mensagens de debug removidos
- **Permissoes de armazenamento** - Acesso ao armazenamento para selecao de pasta do jogo

## Requisitos do Dispositivo

- Android 10+ (API 29)
- Processador ARM64 (aarch64)
- Vulkan 1.1
- Minimo 4GB RAM recomendado

## Estrutura do Projeto

```
SekiroNative/
  app/
    AndroidManifest.xml    - Manifesto do app
    apktool.yml            - Configuracao do apktool
    smali/                 - Codigo smali (bytecode Android)
      LauncherActivity.smali           - Tela inicial
      LauncherActivity$PlayClickListener.smali
      LauncherActivity$FolderClickListener.smali
      LauncherActivity$CheatsClickListener.smali
      CheatsOverlayService.smali       - Servico de overlay dos cheats
      CheatsOverlayService$CloseClickListener.smali
      CheatsOverlayService$CheatToggleListener.smali
  scripts/
    build.py               - Script de build do APK
    patch_so.py             - Script de patch do libsekiro.so
  icons/
    sekiro_icon.png         - Icone do app (512x512)
  sekiro_key2.jks           - Keystore para assinatura
```

## Como Compilar

### Pre-requisitos

- Java JDK 11+
- [apktool](https://ibotpeaches.github.io/Apktool/) v2.7+
- Android SDK Build Tools (apksigner)
- Python 3.6+

### Passos

1. **Descompile o APK original** (se necessario):
   ```bash
   apktool d SekiroOriginal.apk -o apk_decompiled
   ```

2. **Copie os arquivos modificados**:
   ```bash
   cp app/smali/*.smali apk_decompiled/smali/com/sekironative/port/
   cp app/AndroidManifest.xml apk_decompiled/
   ```

3. **Aplique os patches no libsekiro.so**:
   ```bash
   python3 scripts/patch_so.py apk_decompiled/lib/arm64-v8a/libsekiro.so
   ```

4. **Compile o APK**:
   ```bash
   python3 scripts/build.py apk_decompiled SekiroNative.apk
   ```

## Notas Tecnicas

### Patches no Binario Nativo (libsekiro.so)

O arquivo `libsekiro.so` (343MB) contem o jogo inteiro traduzido de x86 para ARM64.
Os patches desabilitam funcoes de startup/splash no codigo ARM64:

| Funcao | Offset | Patch |
|--------|--------|-------|
| `startup::shown()` | `0x11b0ebdc` | `mov w0, #0; ret` |
| `startup::redraw()` | `0x11b0eb94` | `ret` |
| `startup::show_message()` | `0x11b0d260` | `ret` |
| `startup::draw()` | `0x11b0df08` | `ret` |
| `touch::draw_watermark()` | `0x11b04b38` | `ret` |
| `touch::splash::draw()` | `0x11b03b80` | `ret` |
| `touch::splash::text()` | `0x11b03964` | `ret` |
| `touch::splash::bar()` | `0x11b03aa4` | `ret` |

### Alinhamento de Pagina

O `.so` deve estar alinhado a 4096 bytes (page-aligned) no ZIP para `mmap()` funcionar.
O `zipalign` padrao corrompe este APK. O script `build.py` faz o alinhamento manualmente.

### Assinatura

O APK usa assinatura v3 (APK Signature Scheme v3), minSdkVersion 29.

- Keystore: `sekiro_key2.jks`
- Alias: `sekiro`
- Senha: `android`

## Licenca

Este projeto e apenas para fins educacionais e de preservacao.
O jogo original Sekiro: Shadows Die Twice e propriedade da FromSoftware/Activision.
