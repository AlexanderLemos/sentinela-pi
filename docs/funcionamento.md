# Como o sentinela-pi funciona

🇧🇷 Português · [🇺🇸 English](how-it-works.md)

## Ciclo de leitura

- **A cada 1 s** (`FAST_INTERVAL`), leitura rápida de temperatura, frequência e throttling, para pegar picos.
- **A cada 10 s** (`INTERVAL`), grava uma linha com tudo no `.txt` e no `.csv` do dia.
- **A cada hora cheia**, escreve no `.txt` um resumo da hora. Ao encerrar, um resumo da sessão.
- **A cada 60 s**: uso por container Docker, tensão da fonte (Pi 5) e erros do kernel.

## Arquivos (`~/sentinela_logs/`)

| Arquivo | Conteúdo |
|---|---|
| `sentinela_<placa>_<dia>.txt` | leitura humana: colunas alinhadas, resumos, eventos |
| `sentinela_<placa>_<dia>.csv` | planilha (separador `;`, decimal `,`) com todas as colunas |
| `sentinela_<placa>_<dia>_eventos.csv` | `host;data_hora;tipo;detalhe` |
| `sentinela_<placa>_<dia>_docker.csv` | CPU e RAM por container |
| `atual.txt` | atalho para o `.txt` de hoje |
| `relatorios/relatorio_<placa>_<dia>.html` | relatório com gráficos de um dia |
| `exportacoes/` | `.zip` do `sentinela-exportar` quando não há pendrive |

São gerados ~2–3 MB por dia. Os arquivos com mais de `RETENTION_DAYS` dias são apagados, mas **só com o relógio sincronizado**, para nunca apagar logs bons por causa de uma data errada.

## Colunas do `.txt`

| Coluna | Significado |
|---|---|
| `UPTIME` | tempo ligada |
| `CPU%` | uso médio de todos os núcleos no intervalo |
| `FREQ` / `F.MIN` | frequência agora / a menor no intervalo (queda com carga = throttling) |
| `TEMP` / `T.MAX` | temperatura agora / a maior no intervalo |
| `FAN`, `FONTE`, `SSD` | ventoinha (rpm), fonte 5 V, temperatura do SSD. Só aparecem se a placa tiver. |
| `RAM USADA`, `RAM%`, `SWAP%`, `DISCO%` | memória e disco |
| `LEIT/s`, `ESCR/s` | leitura e escrita no disco |
| `REDE RX/s`, `TX/s` | rede recebida e enviada (só interfaces físicas) |
| `WIFI` | sinal em dBm (−30 ótimo, −67 bom, −80 ruim), `OFF` = desconectado |
| `ESTADO` | `OK` ou a lista de alertas |

O `.csv` tem ainda: CPU por núcleo, load average, tensão do núcleo, código de throttling, totais de rede e relógio sincronizado.

## Alertas (coluna `ESTADO`)

| Alerta | Quando |
|---|---|
| `TEMP-ALTA` | temperatura ≥ `TEMP_ALERT` (80 °C) |
| `CPU-ALTA`, `RAM-ALTA`, `DISCO-CHEIO` | ≥ 90 % (configurável) |
| `DISCO-SOMENTE-LEITURA` | o sistema de arquivos virou somente leitura (cartão/SSD com defeito) |
| `DISCO-ERRO` | o kernel relatou erro de disco |
| `SUBTENSAO`, `FREQ-LIMITADA`, `THROTTLE`, `LIMITE-TEMP` | estado da placa em algum segundo do intervalo |
| `THROTTLE-OCORREU` | evento mais curto que 1 s, registrado pela própria placa |
| `WIFI-CAIU`, `SEM-REDE` | Wi-Fi desconectou / nenhuma interface conectada |
| `RELOGIO-NAO-SINC` | hora ainda não sincronizada: datas suspeitas |
| `FAN-PARADA`, `FONTE-BAIXA` | Pi 5: ventoinha parada com a placa quente / fonte < 4,8 V |

Nos alertas de CPU, RAM e temperatura, o log mostra os processos que mais consomem naquele momento (no máximo uma vez por minuto).

## Como a placa parou

Quando a placa volta, o `.txt` mostra o bloco `# >>> REINICIADA!` ou `# >>> DESLIGADA!`, com a hora em que parou, em que ligou e o tempo parada. O `_eventos.csv` ganha uma linha `REINICIO` ou `DESLIGAMENTO` com a categoria:

| Categoria | O que aconteceu | Como o sentinela-pi sabe |
|---|---|---|
| `ocioso` | reinício automático do [ocioso-pi](https://github.com/AlexanderLemos/ocioso-pi) | log do serviço `ocioso-pi` |
| `reinicio-terminal` / `desligamento-terminal` | `sudo reboot` / `sudo poweroff` (mostra comando, usuário e terminal) | log do `sudo` |
| `reinicio-sistema` / `desligamento-sistema` | menu da tela, ou comando sem sudo | `systemd-logind` |
| `queda-energia` | desligou **sem encerrar** e voltou "a frio": falta de energia ou tomada puxada | registro de reset do firmware |
| `travamento` | desligou **sem encerrar** e voltou "a quente": a placa travou e o watchdog reiniciou | registro de reset do firmware |
| `sem-encerramento` | desligou sem encerrar, numa placa que não informa frio/quente (ex.: Pi 5) | — |
| `encerrada` | desligou normalmente, mas a origem não foi encontrada | — |

As fontes são o **journal persistente** do boot anterior e, no Pi 4, o registro de reset do firmware (`/proc/device-tree/chosen/bootloader/rsts`): `0x1000` = ligou na energia, `0x20` = reinício/watchdog.

**Limites:**
- O menu da tela e um `reboot` sem sudo ficam iguais.
- Queda de energia e tomada puxada também: para a placa é a mesma coisa.
- Tentativas de sudo com senha errada são ignoradas.

## Relatórios HTML

`sentinela-relatorio` gera `relatorios/relatorio_<placa>_<dia>.html`, **um por dia**. O relatório tem:
- cartões de resumo;
- gráficos de temperatura (com a linha de alerta), CPU, frequência, RAM, rede, disco e Wi-Fi, com o valor ao passar o mouse;
- tabela **Desligamentos e reinícios**;
- eventos, resumo por hora e Docker.

Nos gráficos, as linhas verticais marcam as paradas: cinza para reinício normal, azul para desligada, vermelho para energia ou travamento.

São gerados **sozinhos**:
- à meia-noite, o dia que terminou;
- ao ligar a placa, os dias que ficaram faltando;
- ao voltar de um desligamento real, também o dia de hoje.

Um dia só é refeito se os dados dele mudaram.

| Opção | Efeito |
|---|---|
| `--dias N` / `--de D --ate D` | um arquivo por dia do período |
| `--junto` | o período num arquivo só |
| `--inicio "AAAA-MM-DD HH:MM" --fim "..."` | só esse intervalo (um turno, por exemplo) |
| `--pendentes [--incluir-hoje]` | só os dias que faltam (usado pelo serviço) |

`sentinela-exportar [--dias N | --de D --ate D]` gera um `.zip` com os logs e a pasta `relatorios/` (um HTML por dia). O arquivo vai para o primeiro pendrive com permissão de escrita ou, se não houver, para `~/sentinela_logs/exportacoes/`.

## Configuração (`/etc/default/sentinela-pi`)

Depois de alterar, rode `sudo systemctl restart sentinela-pi`.

| Opção | Padrão | |
|---|---|---|
| `LOG_DIR` | `~/sentinela_logs` | pasta dos logs |
| `INTERVAL` / `FAST_INTERVAL` | `10` / `1` | segundos entre linhas / leituras rápidas |
| `RETENTION_DAYS` | `30` | dias de histórico |
| `TEMP_ALERT`, `CPU_ALERT`, `RAM_ALERT`, `DISK_ALERT` | `80`, `90`, `90`, `90` | limites de alerta |
| `FONTE_MIN_V`, `FAN_TEMP` | `4.8`, `60` | Pi 5: fonte mínima; temperatura para ventoinha parada virar alerta |
| `SYNC_SECONDS` | `10` | gravação física no cartão a cada N s. Maior = menos escrita, mais perda numa queda de energia. |
| `DOCKER_INTERVAL` | `60` | `0` desliga o Docker |
| `NET_IFACES` | vazio | vazio = automático; ou ex.: `wlan0,eth0` |
| `RELATORIO_DIARIO` | `1` | `0` = não gerar os relatórios sozinho |
| `OCIOSO_UNIT` | `ocioso-pi` | serviço de reinício por inatividade, para identificar os reinícios dele |

## Robustez

- **Se o programa morrer**, o systemd o reinicia em 5 s.
- **Se travar sem morrer**, o watchdog do serviço o reinicia em 90 s.
- **Se a placa inteira congelar**, o watchdog de hardware a reinicia em ~14 s.
- **Gravação:** as linhas vão para o cartão (`fsync`) a cada 10 s. Uma queda de energia perde no máximo a última linha. Na volta, o resumo da sessão interrompida é reconstruído a partir do CSV.
- **Falhas pontuais:** um sensor que falhar mostra `-` e não derruba o monitor.
- **Prioridade baixa** (`Nice=10`): não disputa CPU com o trabalho da placa.

## Pi 4 × Pi 5

O sentinela-pi detecta sozinho: modelo, número de núcleos, faixa de frequência, ventoinha, PMIC (fonte), SSD NVMe e relógio com bateria (RTC).

O Pi 5 segue a documentação oficial, mas ainda não foi validado em placa real. A ventoinha só é detectada se estiver conectada antes de ligar a placa.

## Limitações

- **Temperatura:** só o sensor do processador; não há sensor de ambiente.
- **Relógio do Pi 4:** não tem relógio próprio (RTC). Ligando sem internet, as datas ficam erradas até sincronizar e o alerta `RELOGIO-NAO-SINC` aparece.
- **Fonte do Pi 5:** informa só a tensão, não a corrente.
- **Docker:** a RAM de um container é a soma da RAM dos processos dele (boa aproximação).
