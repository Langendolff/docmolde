"""Command line: docmolde extract|apply|verify|measure|ai|mcp (Portuguese names also work)."""
import argparse
import sys

from . import __version__, api
from .errors import DocmoldeError, TextError
from .i18n import default_lang

ALIASES = {"extrair": "extract", "aplicar": "apply", "verificar": "verify", "medir": "measure", "ia": "ai"}

HELP = {
    "pt": dict(
        desc="A IA edita o texto; o documento mantém a formatação.",
        extract="gera o texto editável de um documento",
        apply="aplica o texto editado sobre o documento original",
        verify="aplica e confere se o resultado bate com o texto",
        measure="compara o tamanho do XML, do texto docmolde e do texto puro",
        ai="edita o documento com o Claude a partir de um pedido (precisa de docmolde[ai])",
        request="o que mudar, em linguagem natural",
        ai_output="documento a gravar (padrão: <nome>-ia.docx)",
        model="modelo do Claude (padrão: {})", effort="esforço do modelo: low, medium, high, xhigh ou max",
        tries="tentativas quando o texto não aplica (padrão: 3)",
        diff="mostra as linhas alteradas", suffix="-ia",
        mcp="inicia o servidor MCP para assistentes de IA (precisa de docmolde[mcp])",
        document="documento .docx original",
        text="arquivo de texto (- = entrada/saída padrão)",
        output="documento .docx a gravar",
        lang="idioma da legenda e das mensagens (pt ou en)",
        track="grava as edições como controle de alterações, para revisar no Word",
        author="autor das alterações controladas (padrão: docmolde)",
        kept="mantidos", rebuilt="reconstruídos", removed="removidos",
        rows_kept="mantidas", rows_rebuilt="reconstruídas", rows_removed="removidas",
        ok="OK: o resultado bate com o texto e as outras partes do arquivo estão intactas.",
        bad="DIFERENÇAS encontradas:", parts="partes alteradas fora do documento:",
        error="erro", line="linha",
    ),
    "en": dict(
        desc="An AI edits the text; the document keeps its formatting.",
        extract="write the editable text of a document",
        apply="apply edited text onto the original document",
        verify="apply and check that the result matches the text",
        measure="compare the size of the XML, the docmolde text and the bare text",
        ai="edit the document from a request, with Claude (needs docmolde[ai])",
        request="what to change, in plain language",
        ai_output="document to write (default: <name>-ai.docx)",
        model="Claude model (default: {})", effort="model effort: low, medium, high, xhigh or max",
        tries="attempts when the text does not apply (default: 3)",
        diff="show the changed lines", suffix="-ai",
        mcp="start the MCP server for AI assistants (needs docmolde[mcp])",
        document="original .docx document",
        text="text file (- = standard input/output)",
        output=".docx document to write",
        lang="language of the legend and messages (pt or en)",
        track="write the edits as tracked changes, to review in Word",
        author="author of the tracked changes (default: docmolde)",
        kept="kept", rebuilt="rebuilt", removed="removed",
        rows_kept="kept", rows_rebuilt="rebuilt", rows_removed="removed",
        ok="OK: the result matches the text and the other parts of the file are unchanged.",
        bad="DIFFERENCES found:", parts="parts changed outside the document:",
        error="error", line="line",
    ),
}


def _read_text(path):
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def _stats_line(stats, h):
    order = [("paragraphs_kept", h["kept"]), ("paragraphs_rebuilt", h["rebuilt"]),
             ("paragraphs_removed", h["removed"]), ("table_rows_kept", h["rows_kept"]),
             ("table_rows_rebuilt", h["rows_rebuilt"]), ("table_rows_removed", h["rows_removed"])]
    par = ", ".join(f"{lbl} {stats.get(k, 0)}" for k, lbl in order[:3])
    rows = ", ".join(f"{lbl} {stats.get(k, 0)}" for k, lbl in order[3:])
    pfx = ("parágrafos", "linhas de tabela") if h is HELP["pt"] else ("paragraphs", "table rows")
    out = f"{pfx[0]}: {par}"
    if any(stats.get(k) for k, _ in order[3:]):
        out += f" | {pfx[1]}: {rows}"
    if stats.get("table_columns_changed"):
        n = stats["table_columns_changed"]
        out += (f" | tabelas com colunas alteradas: {n}" if h is HELP["pt"]
                else f" | tables with changed columns: {n}")
    return out


def _track_args(parser, h):
    parser.add_argument("--track", action="store_true", help=h["track"])
    parser.add_argument("--author", help=h["author"])


def build_parser(lang):
    h = HELP[lang]
    p = argparse.ArgumentParser(prog="docmolde", description=h["desc"])
    p.add_argument("--version", action="version", version=f"docmolde {__version__}")
    p.add_argument("--lang", choices=("pt", "en"), default=lang, help=h["lang"])
    sub = p.add_subparsers(dest="command", required=True)
    e = sub.add_parser("extract", aliases=["extrair"], help=h["extract"])
    e.add_argument("document", help=h["document"])
    e.add_argument("text", nargs="?", default="-", help=h["text"])
    for name in ("apply", "verify"):
        a = sub.add_parser(name, aliases=[k for k, v in ALIASES.items() if v == name], help=h[name])
        a.add_argument("document", help=h["document"])
        a.add_argument("text", help=h["text"])
        a.add_argument("output", help=h["output"])
        _track_args(a, h)
    m = sub.add_parser("measure", aliases=["medir"], help=h["measure"])
    m.add_argument("documents", nargs="+", help=h["document"])
    from .ai import MODEL
    a = sub.add_parser("ai", aliases=["ia"], help=h["ai"])
    a.add_argument("document", help=h["document"])
    a.add_argument("request", help=h["request"])
    a.add_argument("-o", "--output", help=h["ai_output"])
    a.add_argument("--model", default=MODEL, help=h["model"].format(MODEL))
    a.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"), help=h["effort"])
    a.add_argument("--tries", type=int, default=3, help=h["tries"])
    a.add_argument("--diff", action="store_true", help=h["diff"])
    _track_args(a, h)
    sub.add_parser("mcp", help=h["mcp"])
    return p


def _run_ai(args, lang, h):
    import os

    from . import ai
    from .i18n import t
    out = args.output or os.path.splitext(args.document)[0] + h["suffix"] + ".docx"

    def progress(kind, n):
        if kind == "attempt":
            print(t("ai.attempt", lang, n=n), file=sys.stderr, flush=True)

    r = ai.edit(args.document, args.request, out, lang=lang, model=args.model, effort=args.effort,
                tries=args.tries, progress=progress, track=args.track, author=args.author)
    if args.diff:
        print(ai.diff(r["original_text"], r["text"], os.path.basename(args.document)))
    print(_stats_line(r["stats"], h))
    if r["removed"]:
        print(t("ai.removed", lang, ids=", ".join("#" + i for i in r["removed"])), file=sys.stderr)
    u = r["usage"]
    print(t("ai.usage", lang, inp=u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"],
            cache=u["cache_read_input_tokens"], out=u["output_tokens"], n=r["attempts"]))
    print(t("ai.wrote", lang, path=out))
    return 0 if r["verify"]["ok"] else 1


def _utf8_streams():
    """Read and write UTF-8 even where the console uses another code page (Windows)."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    _utf8_streams()
    lang = default_lang()
    if "--lang" in argv:
        i = argv.index("--lang")
        if i + 1 < len(argv) and argv[i + 1] in ("pt", "en"):
            lang = argv[i + 1]
    args = build_parser(lang).parse_args(argv)
    lang = args.lang
    h = HELP[lang]
    cmd = ALIASES.get(args.command, args.command)
    try:
        if cmd == "extract":
            text = api.extract(args.document, lang)
            if args.text == "-":
                sys.stdout.write(text)
            else:
                with open(args.text, "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
        elif cmd == "apply":
            stats = api.apply(args.document, _read_text(args.text), args.output, lang,
                              track=args.track, author=args.author)
            print(_stats_line(stats, h))
        elif cmd == "verify":
            r = api.verify(args.document, _read_text(args.text), args.output, lang,
                           track=args.track, author=args.author)
            print(_stats_line(r["stats"], h))
            if r["ok"]:
                print(h["ok"])
            else:
                print(h["bad"])
                for i, want, got in r["differences"][:10]:
                    print(f"  #{i}\n    - {want}\n    + {got}")
                if r["changed_parts"]:
                    print(f"  {h['parts']} {', '.join(r['changed_parts'])}")
                return 1
        elif cmd == "ai":
            return _run_ai(args, lang, h)
        elif cmd == "mcp":
            from .mcp_server import build_server
            build_server().run("stdio")
        elif cmd == "measure":
            for path in args.documents:
                m = api.measure(path, lang)
                print(f"{path}  [{m['method']}]")
                for key, label in (("xml", "document.xml"), ("docmolde", "docmolde"), ("plain", "plain text")):
                    print(f"  {label:14} {m[key]:>8}  ({100 * m[key] / max(m['xml'], 1):5.1f}%)")
                print(f"  classes {m['classes']}  blocks {m['blocks']}  objects {m['objects']}  "
                      f"tables {m['tables']}")
    except TextError as e:
        where = f"{h['line']} {e.line}: " if e.line else ""
        print(f"docmolde: {h['error']}: {where}{e.message}", file=sys.stderr)
        return 2
    except DocmoldeError as e:
        print(f"docmolde: {h['error']}: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"docmolde: {h['error']}: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
