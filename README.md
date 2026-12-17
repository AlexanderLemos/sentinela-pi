# sentinela-pi 🛡️

🇧🇷 Português · [🇺🇸 English](README.en.md)

A **sentinela** que vigia o seu Raspberry Pi o dia inteiro: temperatura, CPU, memória, disco, rede e energia **a cada 10 segundos**. Ela conta **como a placa desligou** (queda de energia, tomada puxada, travamento, menu, terminal...) e gera sozinha **um relatório com gráficos por dia**.

Feito para placas que ficam ligadas sem ninguém olhando: quiosques, painéis de TV, terminais de chão de fábrica e servidores caseiros.

- Roda como **serviço do systemd** desde o boot, como **usuário comum** (não root), isolado pelo systemd.
- Leve: ~0,1 % do processador e ~22 MB de RAM num Pi 4.
- Funciona **sem internet**: tudo fica gravado na própria placa.
- Pi 4, Pi 5 e posteriores (Raspberry Pi OS 64 bits). No Pi 5 também mede ventoinha, fonte e SSD.

## O que ele registra

| | |
|---|---|
| 🌡️ **Saúde da placa** | CPU (média e por núcleo), frequência, temperatura (picos lidos a cada 1 s), throttling e subtensão, RAM, swap, disco (uso e leitura/escrita), rede, sinal do Wi-Fi |
| ⚠️ **Alertas** | temperatura alta, CPU/RAM/disco cheios, subtensão, throttling, disco somente leitura, erros de disco do kernel, Wi-Fi caiu, sem rede, relógio não sincronizado |
| 🔌 **Como a placa parou** | menu da tela · terminal (`sudo reboot/poweroff`, com usuário e terminal) · **queda de energia ou tomada puxada** · **travamento** (watchdog) · reinício do [ocioso-pi](https://github.com/AlexanderLemos/ocioso-pi), com a hora em que parou, em que voltou e o tempo parada |
| 🐳 **Docker** (opcional) | CPU e RAM por container |
| 🔥 **Culpados** | nos alertas de CPU, RAM ou temperatura, os processos que mais consomem naquele momento |

Os arquivos ficam em `~/sentinela_logs/`, um conjunto por dia: `.txt` para ler, `.csv` para planilha (abre direto no Excel em português) e `relatorios/relatorio_<placa>_<dia>.html`.

## Instalação rápida

```bash
git clone https://github.com/AlexanderLemos/sentinela-pi.git
cd sentinela-pi
sudo bash install.sh
```

O instalador **mostra tudo o que vai mudar e pede confirmação** antes. Para só ver, sem mudar nada: `bash install.sh --simular`.

➡️ Passo a passo, instalação sem internet, como conferir, atualizar e desinstalar: **[INSTALACAO.md](INSTALACAO.md)**

## Uso no dia a dia

| Para... | Comando |
|---|---|
| Ver a placa ao vivo | `sentinela-ao-vivo` (sai com `Ctrl+C`) |
| Saber como ela desligou ou reiniciou | `grep ">>>" ~/sentinela_logs/atual.txt` |
| Relatório de hoje (HTML com gráficos) | `sentinela-relatorio` |
| Um relatório por dia de um período | `sentinela-relatorio --de 2026-01-01 --ate 2026-01-15` |
| Relatório de um turno | `sentinela-relatorio --inicio "2026-01-15 06:30" --fim "2026-01-15 15:00"` |
| Levar logs e relatórios para o pendrive | `sentinela-exportar --dias 2` |
| Estado do serviço | `systemctl status sentinela-pi` |

Os relatórios diários são **gerados sozinhos**: à meia-noite, ao ligar a placa e ao voltar de um desligamento real. Abrem em qualquer navegador, sem internet.

Exemplo do que aparece no log quando a placa volta:

```
# >>> DESLIGADA! Como: QUEDA DE ENERGIA ou tomada puxada (desligou sem encerrar).
# >>> Parou em 2026-01-15 14:02:10  |  ligou em 2026-01-15 14:09:55  |  parada 7min 45s
```

➡️ Colunas, alertas, causas de desligamento, configuração e limitações: **[docs/funcionamento.md](docs/funcionamento.md)**

## Privacidade e segurança

**O que fica gravado (só na placa, nada é enviado para fora):**
- nomes dos processos que mais consomem nos alertas;
- nome da rede Wi-Fi e IPs no cabeçalho de cada sessão;
- nomes dos containers Docker, se você ativar;
- nos desligamentos pelo terminal, **o usuário e o comando sudo** usados.

Considere isso antes de compartilhar os logs.

**Como o serviço é protegido:**
- Roda como **usuário comum**, sem nenhuma capacidade de root (`CapabilityBoundingSet=` vazio, `NoNewPrivileges`).
- **Só grava na pasta de logs.** O resto do sistema é somente leitura (`ProtectSystem=strict`, `ProtectHome=read-only`).
- O acesso ao Docker é **desligado por padrão**. Quem está no grupo `docker` tem poder equivalente a root, por isso só é liberado com `--com-docker`.
- O instalador valida o que recebe, **não roda como root** o serviço, mostra cada alteração antes de fazer e não baixa nada além dos pacotes oficiais do apt.

Para relatar uma falha de segurança, veja [SECURITY.md](SECURITY.md).

## Licença

[MIT](LICENSE) © 2026 AlexanderLemos
