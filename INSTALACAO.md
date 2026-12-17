# Instalação do sentinela-pi

🇧🇷 Português · [🇺🇸 English](INSTALL.md)

## Antes de começar

- **Placa:** Raspberry Pi 4, Pi 5 ou posterior, com **Raspberry Pi OS 64 bits** (Debian 12 ou 13).
- **Usuário comum com sudo.** O usuário padrão do Raspberry Pi OS tem. O serviço vai rodar como esse usuário, nunca como root.
- **Internet**, para instalar duas dependências oficiais (`python3-psutil` e `iw`). Sem internet, veja a [opção C](#opção-c-sem-internet-pendrive).
- **Várias placas?** Escolha antes um **nome único** para cada uma, só com letras minúsculas, números e hífen (ex.: `pi-portaria`, `pi-recepcao`). Sem isso, os logs de placas diferentes se confundem.

Todos os comandos são digitados no **Terminal** da placa (menu › Acessórios › Terminal) ou por SSH, **com o seu usuário**. Não entre como root.

## Opção A: com internet (git), o jeito recomendado

```bash
git clone https://github.com/AlexanderLemos/sentinela-pi.git
cd sentinela-pi
sudo bash install.sh --hostname pi-portaria      # troque pelo nome desta placa
```

O instalador mostra a lista do que vai fazer, por exemplo:

```
O instalador vai:
  1. instalar dependencias pelo apt: python3-psutil
  2. mudar o nome da placa: raspberrypi -> pi-portaria  (/etc/hostname e /etc/hosts)
  3. copiar os programas para /usr/local/bin/ (...)
  4. criar a configuracao /etc/default/sentinela-pi
  5. criar a pasta de logs /home/ana/sentinela_logs (dono: ana)
  6. instalar o servico sentinela-pi (usuario ana, grupos: video adm systemd-journal) e iniciar no boot
  7. tornar o journal do sistema persistente (limite 200 MB) - para saber como a placa desligou
  8. ativar o watchdog de hardware: a placa REINICIA SOZINHA se travar por completo
Continuar? [s/N]
```

Digite `s` e Enter. No final deve aparecer **`OK: sentinela-pi instalado e ATIVO.`**

Se não quiser trocar o nome da placa, rode só `sudo bash install.sh`.

## Opção B: com internet, sem git

```bash
wget https://github.com/AlexanderLemos/sentinela-pi/archive/refs/heads/main.zip -O sentinela-pi.zip
unzip sentinela-pi.zip
cd sentinela-pi-main
sudo bash install.sh --hostname pi-portaria
```

## Opção C: sem internet (pendrive)

Você vai precisar de um computador com internet e de outra placa com o **mesmo sistema**, ou de uma placa que tenha internet por alguns minutos.

1. **Baixe o sentinela-pi:** na página do repositório, botão **Code › Download ZIP**.
2. **Baixe as dependências** numa placa com internet e o mesmo Raspberry Pi OS:
   ```bash
   mkdir ~/pacotes && cd ~/pacotes
   apt download python3-psutil iw
   ```
3. **Copie para o pendrive** o `sentinela-pi-main.zip` e a pasta `pacotes`.
4. **Na placa sem internet**, copie para a pasta pessoal. Pendrives em FAT/exFAT não guardam as permissões do Linux, por isso não instale direto do pendrive:
   ```bash
   ls /media/$USER/                                  # nome do pendrive, ex.: MEUPENDRIVE
   cp -r /media/$USER/MEUPENDRIVE/sentinela-pi-main.zip /media/$USER/MEUPENDRIVE/pacotes ~/
   cd ~ && unzip sentinela-pi-main.zip && cd sentinela-pi-main
   sudo bash install.sh --hostname pi-portaria --pacotes ~/pacotes
   ```
   O instalador mostra o **SHA256** de cada `.deb` antes de instalar, para você conferir a origem.

## Opções do instalador

| Opção | O que faz |
|---|---|
| `--hostname NOME` | dá um nome único à placa |
| `--simular` | só mostra o plano, sem mudar nada (não precisa de sudo) |
| `--com-docker` | mede CPU e RAM por container **com o nome**. Sem ela, os containers aparecem pelo ID curto. ⚠️ Dá ao serviço acesso ao Docker, que equivale a root. |
| `--sem-watchdog` | não ativa o watchdog de hardware |
| `--sem-journal` | não torna o journal persistente. A causa dos desligamentos fica menos precisa. |
| `--usuario NOME` | outro usuário dono dos logs (padrão: quem rodou o sudo) |
| `--pacotes PASTA` | instala as dependências dos `.deb` dessa pasta (sem internet) |
| `--sim` | não pergunta (para scripts) |

## O que o instalador altera no sistema

| Onde | O quê | Desfaz com `uninstall.sh`? |
|---|---|---|
| `/usr/local/bin/` | `sentinela-pi.py`, `sentinela-ao-vivo`, `sentinela-relatorio`, `sentinela-exportar` | sim |
| `/etc/systemd/system/sentinela-pi.service` | o serviço, ativado no boot | sim |
| `/etc/default/sentinela-pi` | configuração. Numa atualização, **a sua é mantida**. | só com `--tudo` |
| `~/sentinela_logs/` | pasta dos logs | **não** (os seus dados ficam) |
| `/etc/systemd/journald.conf.d/90-sentinela-pi.conf` | journal persistente (até 200 MB) | sim |
| `/etc/systemd/system.conf.d/90-sentinela-pi-watchdog.conf` | watchdog de hardware (reinicia a placa se ela travar por 14 s) | sim |
| `/etc/hostname`, `/etc/hosts` | só com `--hostname` | não |
| pacotes `python3-psutil`, `iw` | só se ainda não estiverem instalados | não |

## Conferir se funcionou

```bash
systemctl is-active sentinela-pi     # deve mostrar: active
head -12 ~/sentinela_logs/atual.txt  # cabeçalho da sessão
sentinela-ao-vivo                    # uma linha nova a cada 10 s (sai com Ctrl+C)
```

O cabeçalho deve ter algo assim:

```
# SENTINELA-PI v1.0.0 INICIADO em 2026-01-15 08:00:03  |  host: pi-portaria
# Raspberry Pi 4 Model B Rev 1.5  |  4 nucleos  |  CPU 600-1800 MHz  |  ligada desde ...
```

**Teste recomendado:** reinicie com `sudo reboot`. Quando a placa voltar, rode `grep ">>>" ~/sentinela_logs/atual.txt`. Deve aparecer:

```
# >>> REINICIADA! Como: Reiniciada pelo terminal ("sudo /usr/sbin/reboot" por ana em pts/0).
```

## Atualizar

```bash
cd sentinela-pi && git pull && sudo bash install.sh
```

Sem git, baixe o .zip de novo (opção B ou C) e rode o `install.sh`. A configuração e os logs são mantidos. Opções novas de configuração são acrescentadas sozinhas.

## Desinstalar

```bash
sudo bash uninstall.sh          # remove programas, serviço, journal persistente e watchdog
sudo bash uninstall.sh --tudo   # remove também /etc/default/sentinela-pi
```

Os logs em `~/sentinela_logs/` **nunca** são apagados pelo desinstalador.

## Problemas comuns

| Sintoma | Solução |
|---|---|
| `ERRO: rode com sudo` | Use `sudo bash install.sh` (com `bash`). |
| `ERRO: o servico nao deve rodar como root` | Você entrou como root. Saia (`exit`) e rode com o seu usuário: `sudo bash install.sh`. |
| `Permission denied` ao rodar direto do pendrive | Copie para a pasta pessoal antes (opção C, passo 4). |
| `nao consegui instalar python3-psutil` | Sem internet: use a opção C. |
| `sentinela-ao-vivo: command not found` | Feche e abra o Terminal de novo. |
| O serviço não fica `active` | `journalctl -u sentinela-pi -n 30` mostra o motivo. |
| A causa do desligamento aparece como "origem não identificada" | O journal não estava persistente. Não use `--sem-journal`. |
| Datas erradas e alerta `RELOGIO-NAO-SINC` | A placa ligou sem internet e o Pi 4 não tem relógio próprio. As datas se corrigem quando a internet voltar. |
| A placa reinicia a cada ~40 min | Não é o sentinela-pi: é o [ocioso-pi](https://github.com/AlexanderLemos/ocioso-pi), se estiver instalado. |
