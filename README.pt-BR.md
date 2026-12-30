# docmolde

**A IA edita o texto; o documento mantém a formatação.**

[Read in English](README.md)

O docmolde transforma um documento do Word (`.docx`) num texto enxuto que uma
IA (ou uma pessoa) consegue ler e editar, e depois aplica o texto editado de
volta no arquivo original **sem perder a formatação**: estilos, formatação
direta, tabelas, imagens, notas de rodapé, campos, cabeçalhos, configuração de
página.

O documento é o **molde**; o texto é derramado dentro dele.

```
relatorio.docx ──extrair──▶ relatorio.txt ──IA edita──▶ relatorio.txt ──aplicar──▶ novo.docx
                                                         (o relatorio.docx original é o molde)
```

## Por quê

Um `.docx` é XML. O texto fica enterrado na marcação: um projeto de 12 páginas
tem 55 mil tokens de XML para 5 mil de texto. Pedir para uma IA editar o XML
gasta contexto e quebra coisas; dar só o texto perde a formatação na volta. O
docmolde fica no meio:

| Documento | XML cru | texto docmolde | só texto |
|---|---|---|---|
| Projeto de 12 páginas, 16 formatos, 3 tabelas | 55.323 | 6.050 (10,9%) | 4.939 |
| Relatório com 18 imagens e 4 tabelas | 188.490 | 9.644 (5,1%) | 7.514 |

(tokens, cl100k)

## Instalar

```bash
uv tool install docmolde        # ou: pipx install docmolde
uv tool install 'docmolde[ai]'  # com o comando `docmolde ia`
```

Python 3.10 ou mais novo. A única dependência é o `lxml` (o `docmolde ia` também precisa do `anthropic`, que o extra `ai` instala).

## Usar

```bash
docmolde extrair   relatorio.docx relatorio.txt
# ... edite relatorio.txt (uma IA, ou você) ...
docmolde aplicar   relatorio.docx relatorio.txt novo.docx
docmolde verificar relatorio.docx relatorio.txt novo.docx   # aplica e confere
docmolde medir     relatorio.docx                           # compara tamanhos
docmolde aplicar   relatorio.docx relatorio.txt novo.docx --track --author "Ana"
```

Os comandos também têm nomes em inglês (`extract`, `apply`, `verify`,
`measure`). `--lang pt|en` escolhe o idioma da legenda, das descrições das
classes e das mensagens; o padrão segue o idioma do sistema (ou a variável
`DOCMOLDE_LANG`). A sintaxe do texto fica em inglês nos dois casos, então um
documento sempre gera o mesmo texto.

Em Python:

```python
import docmolde

texto = docmolde.extract("relatorio.docx", lang="pt")
texto = texto.replace("Rascunho", "Versão final")
docmolde.apply("relatorio.docx", texto, "novo.docx", lang="pt")
```

## O formato do texto

```
%   center-bold: centralizado, negrito — ex.: "UNIVERSIDADE FEDERAL DE EXEMPLO"
%   Heading1: estilo heading 1 — ex.: "1 INTRODUÇÃO"
%   body: justificado, recuo 1ª linha 1,25 cm — ex.: "Este relatório apresenta"
%
[center-bold] UNIVERSIDADE FEDERAL DE EXEMPLO
[empty x3]
[Heading1] {#2 bookmark}1 INTRODUÇÃO
Cita uma fonte{#3 note @note1} e aponta para {#4 link:"um site"}.
A água é H~2~O e 10^3^ é mil; palavras em **negrito** e *itálico*.
[#3 table]
| Atividade | Mar. | Abr. | Mai. |
| Redação | {shade} |  |  |

[@header1 sections 1, 2]
[Header-right] Relatório de exemplo

[@note1]
[FootnoteText] {#9 note number} Uma nota de rodapé.
```

- **Uma linha por parágrafo.** `[center-bold]`, `[Heading1]`: a **classe** do
  parágrafo, um grupo de parágrafos com a mesma formatação (estilo *e*
  formatação direta, porque modelos reais, como os da ABNT, quase sempre são
  formatados à mão). A classe mais usada é o corpo e não leva tag. A legenda no
  topo descreve cada classe, para a IA saber qual usar.
- `**negrito**`, `*itálico*`, `^sobrescrito^`, `~subscrito~`, `\n` quebra de
  linha. As marcas são relativas à classe: numa classe em negrito, `**x**`
  quer dizer *sem* negrito.
- `{#n ...}`: objeto dentro do parágrafo (imagem, nota de rodapé, campo,
  link, marcador do sumário). Pode ser movido ou apagado, não editado.
- `[#n ...]`: bloco preservado (sumário, quebra de seção, tabela com células
  mescladas na vertical). Pode ser movido ou apagado.
- `[#n table]` seguido de linhas `| célula | célula |`: tabela editável.
  Linhas podem ser editadas, criadas (copiam o formato da linha vizinha) ou
  apagadas, e dá para criar ou remover colunas mudando todas as linhas do
  mesmo jeito (linhas de título mescladas se ajustam). Na célula, `\p` começa outro
  parágrafo, `\|` é uma barra literal e `{shade}` sombreia a
  célula, por exemplo para marcar um mês num cronograma.
- `[@header1]`, `[@footer1]`, `[@note1]`, `[@endnote1]`: depois do corpo,
  o texto de cada cabeçalho, rodapé e nota, no mesmo formato. Uma parte que
  fica de fora do texto editado não muda. `{#3 note @note1}` é a referência
  à nota 1.
- `[empty x3]`: três parágrafos vazios. Linhas que começam com `%` são ignoradas.
- Escape `\ * ^ ~ { |` com barra invertida; um parágrafo de corpo que começa
  com `[` é escrito `\[`.

A especificação completa está em [docs/FORMAT.md](docs/FORMAT.md) (em
inglês), e em [examples/](examples/) há um documento, o texto dele nos dois
idiomas, uma versão editada e o resultado.

## Como a aplicação funciona

O texto editado é aplicado **sobre o arquivo original**:

- Parágrafo cuja classe e texto não mudaram é copiado do original, com tudo o
  que tinha.
- Parágrafo novo ou editado é reconstruído a partir da classe: o formato de
  parágrafo e o formato de fonte dominante da classe, mais as marcas de
  negrito, itálico, sobrescrito e subscrito do texto. Um "sem negrito"
  explícito do original é mantido, para o texto não herdar negrito de um
  estilo. Num parágrafo editado, as palavras que não mudaram mantêm a
  própria formatação (uma palavra em vermelho, um tamanho diferente), e a
  palavra que substitui outra herda a formatação dela.
- Linhas e células de tabela seguem a mesma lógica; linha nova copia bordas,
  larguras e fontes da vizinha.
- Cabeçalhos, rodapés e notas seguem a mesma lógica, quando a seção deles está
  no texto. Só o `word/document.xml` e os arquivos de cabeçalho, rodapé e
  notas podem mudar, e só se o conteúdo mudou. Todas as outras partes do
  arquivo (estilos, imagens, numeração, configurações) saem byte a byte
  iguais.

O `verificar` relê o resultado e compara, parágrafo por parágrafo, o formato
de parágrafo, o formato de fonte e as marcas, e, célula por célula, o texto,
a formatação e o sombreamento, com o que o texto pediu.

### Controle de alterações

Com `--track` (`track=True` em Python e nas ferramentas do MCP), as edições
são gravadas como controle de alterações do Word, em nome de `--author`
(padrão `docmolde`; `Claude` no `docmolde ia`). Assim uma pessoa revisa no
Word ou no LibreOffice e aceita ou rejeita cada uma:

- parágrafo editado é comparado palavra por palavra: só as palavras que
  mudaram aparecem como apagadas e inseridas, e uma palavra que só mudou de
  formatação (passou a negrito, por exemplo) vira uma alteração de formatação;
- parágrafos e linhas de tabela novos aparecem como inseridos; os removidos
  continuam no documento, marcados como apagados; um parágrafo movido aparece
  apagado onde estava e inserido onde foi parar;
- numa tabela, a célula editada mostra o texto antigo apagado e o novo
  inserido, e a célula cujo sombreamento mudou ganha uma alteração de
  formatação. Se colunas forem criadas ou removidas, a tabela antiga aparece
  apagada e a nova inserida;
- cabeçalhos, rodapés e notas seguem a mesma lógica.

O `verificar --track` confere que aceitar todas as alterações dá exatamente o
que o `aplicar` normal grava, e que rejeitar todas devolve o original.

## Usar com uma IA

### Com o Claude, num comando

```bash
uv tool install 'docmolde[ai]'
ant auth login                  # ou defina ANTHROPIC_API_KEY
docmolde ia relatorio.docx "Transforme o cronograma num plano mensal até junho" -o novo.docx --diff
```

O `docmolde ia` envia o texto do documento e o pedido ao Claude
(`claude-opus-5-5` por padrão; `--model` e `--effort` mudam isso), aplica a
resposta sobre o original e confere o resultado. Se a resposta não aplicar, o
erro volta para o modelo, até `--tries` vezes (3). Ele avisa quando o modelo
removeu uma figura, nota ou tabela, nunca sobrescreve o original e mostra os
tokens usados. Só o texto vai para a API, não o arquivo. As credenciais vêm
do `ant auth login` (a CLI da Anthropic) ou de `ANTHROPIC_API_KEY`; o uso é
cobrado nessa conta da API do Claude.

Em Python: `docmolde.ai.edit("relatorio.docx", "pedido", "novo.docx")`.

### Dentro do Claude Code, do Claude Desktop e de outros clientes MCP

```bash
claude mcp add docmolde -- uvx --from 'docmolde[mcp]' docmolde mcp
```

No Claude Desktop, acrescente isto ao `claude_desktop_config.json`:

```json
{"mcpServers": {"docmolde": {"command": "uvx", "args": ["--from", "docmolde[mcp]", "docmolde", "mcp"]}}}
```

O assistente ganha quatro ferramentas: `extract` (lê o documento como texto
docmolde), `replace` (troca trechos desse texto e grava um documento novo, sem
reenviar o resto), `apply` (aplica um texto editado inteiro) e `measure`. O
`replace` e o `apply` conferem o resultado, avisam sobre objetos removidos e
nunca alteram o original. Não precisa de chave de API: quem edita é o próprio
assistente com quem você está conversando. Precisa do Python 3.11 ou mais novo.

### Em chats de IA no navegador (uma skill)

Chats no navegador não conseguem rodar o docmolde do seu computador, então o
docmolde também vem como **skill**: um zip com instruções para a IA e o código
do docmolde dentro. A IA executa o docmolde no ambiente de código do próprio
chat, sobre o .docx que você anexou, e entrega o arquivo editado para baixar.
Ela lê o mesmo texto compacto do servidor MCP, então a economia de tokens é a
mesma, e o documento não sai da conversa.

Baixe o `docmolde-skill.zip` da
[última versão](https://github.com/Langendolff/docmolde/releases/latest)
(ou gere com `python skill/build_skill.py`).

- **claude.ai**: ative a execução de código e envie o zip como skill nas
  Configurações (Recursos, Skills). Anexe um .docx e peça a mudança.
- **Outros chats que rodam Python sobre arquivos enviados** (ChatGPT e
  outros): anexe o zip e o .docx e escreva: *"Descompacte docmolde-skill.zip
  e siga docmolde/SKILL.md para editar meu documento: ..."*. Precisa de
  Python 3.10+ e `lxml`, que esses ambientes costumam ter. Ainda não foi
  testado em todas as plataformas.

Use o servidor MCP quando a IA roda no seu computador, e a skill no navegador.

### Com qualquer modelo

O texto se explica sozinho: dê ao modelo o texto extraído e o pedido, e peça o
texto inteiro de volta.

```
Você edita documentos no formato docmolde descrito nas linhas % do texto.
Devolva o documento INTEIRO editado, sem comentários antes ou depois.
Use só as classes da legenda. Não invente [#n] nem {#n}: eles só podem ser
movidos ou apagados.
```

Se o `aplicar` falhar, o erro diz a linha e o problema (`classe [p99]
desconhecida`, `a tabela [#3] tem 11 colunas, mas a linha tem 3 células`):
devolva para o modelo e peça o texto corrigido.

## Limitações

- Só Word. PowerPoint, planilhas e OpenDocument estão planejados.
- Tabelas com células mescladas na vertical, ou tabela dentro de célula, são
  blocos fechados.
- Não dá para criar notas, cabeçalhos ou rodapés novos, só editar os que existem.
- Títulos novos só entram no sumário depois de atualizá-lo no Word (F9) ou no
  LibreOffice.

## Desenvolver

A skill fica em [skill/](skill/): `SKILL.md` (as instruções), `scripts/`,
`evals/` (casos de teste) e `build_skill.py`, que empacota o código em
`dist/docmolde-skill.zip`. Cada versão publicada anexa o zip.

```bash
git clone https://github.com/Langendolff/docmolde && cd docmolde
uv sync
uv run pytest
```

Os testes montam os documentos por código ([tests/docxbuild.py](tests/docxbuild.py));
nenhum documento real é necessário. Com o LibreOffice (`soffice`) ou o
Wordcraft (`wordcraft-cli`) instalados, testes extras conferem se os arquivos
editados abrem e passam na validação. Veja [CONTRIBUTING.md](CONTRIBUTING.md).

## Licença

[Apache License 2.0](LICENSE).
