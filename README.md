# radar-de-novidades

Avisa no **WhatsApp** quando sai versão nova de um projeto no GitHub ou post novo num blog. Um arquivo Python, sem dependência: roda no PC, numa VPS ou num **Android velho com Termux**.

*English: sends new GitHub releases and RSS/Atom posts to WhatsApp through Evolution API. One stdlib-only Python file.*

## O que chega

```
*Novidades* 25/12 08:00

▸ Claude Code: v2.1.358
  - Bug fixes and reliability improvements
  https://github.com/anthropics/claude-code/releases/tag/v2.1.358
```

## Instalar

Precisa de Python 3.8+ e de uma instância da [Evolution API](https://github.com/EvolutionAPI/evolution-api) ligada ao seu WhatsApp.

1. Copie `config.env.example` para `config.env` e preencha. Esse arquivo fica fora do Git.
2. Veja o que ele acharia, sem mandar nada:

```bash
python radar.py --testar
```

3. Rode de verdade com `python radar.py` e agende. No cron, a cada 2 horas:

```
0 */2 * * * cd /caminho/radar-de-novidades && python radar.py >> radar.log 2>&1
```

## Escolher as fontes

Edite o `feeds.json`:

```json
[
  {"nome": "n8n", "tipo": "github", "url": "https://api.github.com/repos/n8n-io/n8n/releases", "filtro": "^n8n@"},
  {"nome": "Blog do n8n", "tipo": "rss", "url": "https://blog.n8n.io/rss/"}
]
```

- `tipo`: `github` para a lista de versões de um projeto, `rss` para RSS ou Atom.
- `filtro` (opcional): expressão regular sobre a versão ou o título. O n8n, por exemplo, publica cada versão também como `stable` e `beta`; o filtro acima evita o aviso repetido.

## Como ele se comporta

- Cada novidade é mandada uma vez só. O que já foi visto fica em `vistos.json`.
- Se o WhatsApp falhar, nada é marcado como visto e a próxima rodada tenta de novo.
- Se uma fonte sair do ar, as outras continuam.
- A primeira rodada manda até 5 itens de cada fonte.

## Testes

```bash
python -m unittest test_radar
```

Não usam a internet: o WhatsApp de teste é um servidor local. O envio por uma Evolution API real não faz parte deles.

## Licença

MIT.
