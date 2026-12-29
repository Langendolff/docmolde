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
```

Python 3.10 ou mais novo. A única dependência é o `lxml`.

## Usar

```bash
docmolde extrair   relatorio.docx relatorio.txt
# ... edite relatorio.txt (uma IA, ou você) ...
docmolde aplicar   relatorio.docx relatorio.txt novo.docx
docmolde verificar relatorio.docx relatorio.txt novo.docx   # aplica e confere
docmolde medir     relatorio.docx                           # compara tamanhos
```

Os comandos também têm nomes em inglês (`extract`, `apply`, `verify`,
`measure`). `--lang pt|en` escolhe o idioma da legenda e das mensagens; o
padrão segue o idioma do sistema (ou a variável `DOCMOLDE_LANG`).

Em Python:

```python
import docmolde

texto = docmolde.extract("relatorio.docx", lang="pt")
texto = texto.replace("Rascunho", "Versão final")
docmolde.apply("relatorio.docx", texto, "novo.docx", lang="pt")
```

## O formato do texto

```
%   p1: centralizado, negrito — ex.: "UNIVERSIDADE FEDERAL DE EXEMPLO"
%   Heading1: estilo heading 1 — ex.: "1 INTRODUÇÃO"
%   corpo: justificado, recuo 1ª linha 1,25 cm — ex.: "Este relatório apresenta"
%
[p1] UNIVERSIDADE FEDERAL DE EXEMPLO
[p2 x3]
[Heading1] {#2 marca}1 INTRODUÇÃO
Cita uma fonte{#3 nota} e aponta para {#4 link:"um site"}.
A água é H~2~O e 10^3^ é mil; palavras em **negrito** e *itálico*.
[#3 tabela]
| Atividade | Mar. | Abr. | Mai. |
| Redação | {fundo} |  |  |
```

- **Uma linha por parágrafo.** `[p1]`, `[Heading1]`: a **classe** do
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
- `[#n tabela]` seguido de linhas `| célula | célula |`: tabela editável.
  Linhas podem ser editadas, criadas (copiam o formato da linha vizinha) ou
  apagadas; o número de colunas é fixo. Na célula, `\p` começa outro
  parágrafo, `\|` é uma barra literal e `{fundo}` (ou `{shade}`) sombreia a
  célula, por exemplo para marcar um mês num cronograma.
- `[p2 x3]`: três parágrafos vazios. Linhas que começam com `%` são ignoradas.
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
  estilo.
- Linhas e células de tabela seguem a mesma lógica; linha nova copia bordas,
  larguras e fontes da vizinha.
- Só o `word/document.xml` é regravado. Todas as outras partes do arquivo
  (estilos, cabeçalhos, rodapés, imagens, numeração, notas) saem byte a byte
  iguais.

O `verificar` relê o resultado e compara, parágrafo por parágrafo, o formato
de parágrafo, o formato de fonte e as marcas, e, célula por célula, o texto,
a formatação e o sombreamento, com o que o texto pediu.

## Usar com uma IA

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
devolva para o modelo e peça o texto corrigido. Comandos de IA prontos e um
servidor MCP estão planejados (veja o [histórico de versões](CHANGELOG.md)).

## Limitações (0.1)

- Só Word. PowerPoint, planilhas e OpenDocument estão planejados.
- Tabelas com células mescladas na vertical, ou tabela dentro de célula, são
  blocos fechados. Não dá para criar ou remover colunas.
- O texto de notas de rodapé, cabeçalhos e rodapés não aparece (só a
  referência `{#n nota}`).
- Num parágrafo editado, formatação de trecho que não seja negrito, itálico,
  sobrescrito ou subscrito (cor ou tamanho diferente em poucas palavras) volta
  ao formato da classe.
- Os nomes das classes (`p1`, `p2`) seguem a ordem de aparição e podem mudar
  entre extrações; a formatação que eles representam não muda.
- Títulos novos só entram no sumário depois de atualizá-lo no Word (F9) ou no
  LibreOffice.

## Desenvolver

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
