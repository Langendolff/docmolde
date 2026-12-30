"""Messages in Portuguese and English.

The language changes only what people and AIs read: the legend at the top of
the extracted text, class descriptions and error messages. The syntax of the
text (class and part names, {shade}, object labels) is always in English;
Portuguese names from docmolde 0.2 are still accepted.
"""
import locale
import os

LANGS = ("pt", "en")

MESSAGES = {
    # ---- legend
    "legend.header": {
        "pt": "docmolde: cada linha é um parágrafo. Linha sem [tag] = corpo.",
        "en": "docmolde: each line is a paragraph. A line without a [tag] = body.",
    },
    "legend.marks": {
        "pt": "**negrito** *itálico* ^sobrescrito^ ~subscrito~ \\n = quebra de linha.",
        "en": "**bold** *italic* ^superscript^ ~subscript~ \\n = line break.",
    },
    "legend.atoms": {
        "pt": "{#n} = objeto no texto (imagem, nota, campo, link): pode mover ou apagar, não editar.",
        "en": "{#n} = object in the text (picture, note, field, link): move or delete it, do not edit it.",
    },
    "legend.blocks": {
        "pt": "[#n ...] = bloco preservado (sumário, quebra de seção, tabela mesclada): pode mover ou apagar.",
        "en": "[#n ...] = kept block (table of contents, section break, merged table): move or delete it.",
    },
    "legend.empty": {
        "pt": "[tag xN] = N parágrafos vazios. Linhas com % são ignoradas.",
        "en": "[tag xN] = N empty paragraphs. Lines starting with % are ignored.",
    },
    "legend.table1": {
        "pt": "Tabela editável: [#n table] e, abaixo, uma linha \"| célula | célula |\" por linha da",
        "en": "Editable table: [#n table] followed by one line \"| cell | cell |\" per table",
    },
    "legend.table2": {
        "pt": "  tabela. Linhas podem ser editadas, criadas (herdam o formato da vizinha) ou apagadas;",
        "en": "  row. Rows can be edited, added (they copy the format of the row next to them) or deleted;",
    },
    "legend.table3": {
        "pt": "  toda linha tem o mesmo número de células. Na célula: \\p = novo parágrafo, \\| = barra,",
        "en": "  every row has the same number of cells. In a cell: \\p = new paragraph, \\| = a bar,",
    },
    "legend.table4": {
        "pt": "  {shade} = célula sombreada (ex.: mês marcado num cronograma).",
        "en": "  {shade} = shaded cell (e.g. a month marked in a schedule).",
    },
    "legend.parts1": {
        "pt": "[@nome ...] = começo de um cabeçalho, rodapé ou nota; as linhas até o próximo [@...]",
        "en": "[@name ...] = start of a header, footer or note; the lines up to the next [@...]",
    },
    "legend.parts2": {
        "pt": "  são o texto dele. Sem a linha [@nome], a parte fica como está. {#n note @note1} = nota 1.",
        "en": "  are its text. Without the [@name] line, that part stays as it is. {#n note @note1} = note 1.",
    },
    "legend.classes": {"pt": "Classes:", "en": "Classes:"},
    # ---- other parts
    "part.body": {"pt": "o corpo", "en": "the body"},
    "part.section": {"pt": "seção {n}{page}", "en": "section {n}{page}"},
    "part.sections": {"pt": "seções {n}{page}", "en": "sections {n}{page}"},
    "part.default": {"pt": "", "en": ""},
    "part.first": {"pt": ", primeira página", "en": ", first page"},
    "part.even": {"pt": ", páginas pares", "en": ", even pages"},
    # ---- block and object names (labels only: the text is parsed by number)
    "kind.table": {"pt": "tabela", "en": "table"},
    "kind.section": {"pt": "quebra de seção", "en": "section break"},
    "kind.toc": {"pt": "sumário automático", "en": "table of contents"},
    "kind.block": {"pt": "bloco", "en": "block"},
    "kind.image": {"pt": "imagem", "en": "picture"},
    "kind.object": {"pt": "objeto", "en": "object"},
    "kind.note": {"pt": "nota", "en": "note"},
    "kind.symbol": {"pt": "símbolo", "en": "symbol"},
    "kind.comment": {"pt": "comentário", "en": "comment"},
    "kind.ruby": {"pt": "ruby", "en": "ruby"},
    "kind.link": {"pt": "link", "en": "link"},
    "kind.field": {"pt": "campo", "en": "field"},
    "kind.formula": {"pt": "fórmula", "en": "formula"},
    "kind.change": {"pt": "alteração", "en": "tracked change"},
    "kind.text": {"pt": "texto", "en": "text"},
    "kind.bookmark": {"pt": "marca", "en": "bookmark"},
    "kind.pagebreak": {"pt": "quebra de página", "en": "page break"},
    "kind.notemark": {"pt": "número da nota", "en": "note number"},
    "kind.tab": {"pt": "tabulação", "en": "tab"},
    # ---- class descriptions
    "desc.style": {"pt": "estilo {}", "en": "style {}"},
    "desc.center": {"pt": "centralizado", "en": "centered"},
    "desc.both": {"pt": "justificado", "en": "justified"},
    "desc.right": {"pt": "à direita", "en": "right-aligned"},
    "desc.left": {"pt": "à esquerda", "en": "left-aligned"},
    "desc.firstLine": {"pt": "recuo 1ª linha {} cm", "en": "first-line indent {} cm"},
    "desc.leftIndent": {"pt": "recuo esq. {} cm", "en": "left indent {} cm"},
    "desc.hanging": {"pt": "recuo deslocado {} cm", "en": "hanging indent {} cm"},
    "desc.line": {"pt": "entrelinha {}", "en": "line spacing {}"},
    "desc.list": {"pt": "lista", "en": "list"},
    "desc.before": {"pt": "espaço antes {} pt", "en": "space before {} pt"},
    "desc.after": {"pt": "espaço depois {} pt", "en": "space after {} pt"},
    "desc.bold": {"pt": "negrito", "en": "bold"},
    "desc.italic": {"pt": "itálico", "en": "italic"},
    "desc.caps": {"pt": "maiúsculas", "en": "all caps"},
    "desc.default": {"pt": "padrão do documento", "en": "document default"},
    "desc.example": {"pt": "ex.:", "en": "e.g."},
    "desc.empty": {"pt": "(só linhas vazias)", "en": "(empty lines only)"},
    # ---- errors
    "err.block": {
        "pt": "o bloco [#{bid}] não existe no original.",
        "en": "block [#{bid}] does not exist in the original.",
    },
    "err.atom": {
        "pt": "o objeto {{#{aid}}} não existe no original.",
        "en": "object {{#{aid}}} does not exist in the original.",
    },
    "err.atom_part": {
        "pt": "o objeto {{#{aid}}} é de {home} e não pode ir para {here}.",
        "en": "object {{#{aid}}} belongs to {home} and cannot move to {here}.",
    },
    "err.block_part": {
        "pt": "o bloco [#{bid}] é de {home} e não pode ir para {here}.",
        "en": "block [#{bid}] belongs to {home} and cannot move to {here}.",
    },
    "err.part": {
        "pt": "parte [@{name}] desconhecida. Válidas: {valid}",
        "en": "unknown part [@{name}]. Valid parts: {valid}",
    },
    "err.part_twice": {
        "pt": "a parte [@{name}] aparece duas vezes.",
        "en": "part [@{name}] appears twice.",
    },
    "err.class": {
        "pt": "classe [{name}] desconhecida. Válidas: {valid}",
        "en": "unknown class [{name}]. Valid classes: {valid}",
    },
    "err.row_outside": {
        "pt": "linha de tabela fora de uma tabela editável.",
        "en": "table row outside an editable table.",
    },
    "err.columns": {
        "pt": "a tabela [#{bid}] tem {cols} colunas, mas a linha tem {cells} células.",
        "en": "table [#{bid}] has {cols} columns, but the row has {cells} cells.",
    },
    "err.not_docx": {
        "pt": "{path} não é um documento Word (.docx).",
        "en": "{path} is not a Word document (.docx).",
    },
    "err.line": {"pt": "linha {line}: {msg}", "en": "line {line}: {msg}"},
    # docmolde ai
    "ai.retry": {
        "pt": "O texto não pôde ser aplicado: {error}\nCorrija e devolva o documento INTEIRO.",
        "en": "The text could not be applied: {error}\nFix it and return the WHOLE document again.",
    },
    "ai.same_file": {
        "pt": "o resultado não pode sobrescrever o documento original; escolha outro arquivo de saída.",
        "en": "the result cannot overwrite the original document; choose another output file.",
    },
    "ai.refused": {
        "pt": "o modelo recusou o pedido (categoria: {category}).",
        "en": "the model declined the request (category: {category}).",
    },
    "ai.too_long": {
        "pt": "o documento editado não coube numa resposta do modelo.",
        "en": "the edited document did not fit in one answer from the model.",
    },
    "ai.gave_up": {
        "pt": "o modelo não conseguiu um texto válido em {tries} tentativas. Último erro: {error}",
        "en": "the model did not produce a valid text in {tries} attempts. Last error: {error}",
    },
    "ai.missing_sdk": {
        "pt": "o comando ai precisa do pacote anthropic: uv tool install 'docmolde[ai]' (ou pip install 'docmolde[ai]').",
        "en": "the ai command needs the anthropic package: uv tool install 'docmolde[ai]' (or pip install 'docmolde[ai]').",
    },
    "ai.no_credentials": {
        "pt": "sem credenciais da API do Claude: rode `ant auth login` ou defina ANTHROPIC_API_KEY.",
        "en": "no Claude API credentials: run `ant auth login` or set ANTHROPIC_API_KEY.",
    },
    "ai.attempt": {"pt": "Claude está editando (tentativa {n})…", "en": "Claude is editing (attempt {n})…"},
    "ai.removed": {
        "pt": "atenção: a IA removeu objetos ou blocos: {ids}",
        "en": "warning: the AI removed objects or blocks: {ids}",
    },
    "ai.usage": {
        "pt": "tokens: entrada {inp} (cache {cache}), saída {out} | tentativas: {n}",
        "en": "tokens: input {inp} (cached {cache}), output {out} | attempts: {n}",
    },
    "ai.wrote": {"pt": "gravado: {path}", "en": "written: {path}"},
    # docmolde mcp
    "mcp.python": {"pt": "o servidor MCP precisa do Python 3.11 ou mais novo.",
                   "en": "the MCP server needs Python 3.11 or newer."},
    "mcp.missing_sdk": {
        "pt": "o servidor MCP precisa do pacote mcp: uv tool install 'docmolde[mcp]' (ou pip install 'docmolde[mcp]').",
        "en": "the MCP server needs the mcp package: uv tool install 'docmolde[mcp]' (or pip install 'docmolde[mcp]').",
    },
}


def default_lang():
    """Portuguese when the system language is Portuguese, English otherwise."""
    for var in ("DOCMOLDE_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(var, "")
        if val:
            return "pt" if val.lower().startswith("pt") else "en"
    try:
        loc = locale.getlocale()[0] or ""
    except ValueError:
        loc = ""
    return "pt" if loc.lower().startswith("pt") else "en"


def t(key, lang, *args, **kwargs):
    text = MESSAGES[key][lang if lang in LANGS else "en"]
    return text.format(*args, **kwargs) if (args or kwargs) else text
