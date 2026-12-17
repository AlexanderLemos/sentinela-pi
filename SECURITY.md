# Segurança · Security

## 🇧🇷 Relatar uma vulnerabilidade

**Não abra uma issue pública.** Use o relato privado do GitHub: aba **Security › Report a vulnerability** deste repositório ([link direto](https://github.com/AlexanderLemos/sentinela-pi/security/advisories/new)).

Inclua a versão, o modelo da placa e do sistema e os passos para reproduzir. Você recebe uma resposta assim que possível. Correções de segurança saem na versão mais recente.

## 🇺🇸 Reporting a vulnerability

**Do not open a public issue.** Use GitHub private reporting: this repository's **Security › Report a vulnerability** tab ([direct link](https://github.com/AlexanderLemos/sentinela-pi/security/advisories/new)).

Include the version, board/OS model and steps to reproduce. You will get a reply as soon as possible. Security fixes are released on the latest version.

## Modelo de segurança · Security model

- 🇧🇷 O serviço roda como **usuário comum**:
  - sem capacidades de root;
  - grava só em `LOG_DIR`;
  - resto do sistema somente leitura (veja `sentinela-pi.service`).

  O acesso ao Docker (grupo `docker`, equivalente a root) só existe com `--com-docker`. O `install.sh` roda como root uma única vez e valida a entrada (nome da placa, usuário, caminho dos logs) antes de alterar qualquer coisa. Os logs ficam só na placa e podem conter nomes de processos, SSID e comandos `sudo` de desligamento.
- 🇺🇸 The service runs as a **regular user**:
  - no root capabilities;
  - writes only to `LOG_DIR`;
  - the rest of the system is read-only (see `sentinela-pi.service`).

  Docker access (`docker` group, root-equivalent) only exists with `--com-docker`. `install.sh` runs as root once and validates its input (board name, user, log path) before changing anything. Logs stay on the board and may contain process names, SSID and shutdown `sudo` commands.
