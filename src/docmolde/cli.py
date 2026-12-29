"""Command line: docmolde extract|apply|verify|measure (Portuguese names also work)."""
import argparse
import sys

from . import __version__, api
from .errors import DocmoldeError, TextError
from .i18n import default_lang

ALIASES = {"extrair": "extract", "aplicar": "apply", "verificar": "verify", "medir": "measure"}

HELP = {
    "pt": dict(
        desc="A IA edita o texto; o documento mantém a formatação.",
        extract="gera o texto editável de um documento",
        apply="aplica o texto editado sobre o documento original",
        verify="aplica e confere se o resultado bate com o texto",
        measure="compara o tamanho do XML, do texto docmolde e do texto puro",
        document="documento .docx original",
        text="arquivo de texto (- = entrada/saída padrão)",
        output="documento .docx a gravar",
        lang="idioma da legenda e das mensagens (pt ou en)",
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
        document="original .docx document",
        text="text file (- = standard input/output)",
        output=".docx document to write",
        lang="language of the legend and messages (pt or en)",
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
    m = sub.add_parser("measure", aliases=["medir"], help=h["measure"])
    m.add_argument("documents", nargs="+", help=h["document"])
    return p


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
            stats = api.apply(args.document, _read_text(args.text), args.output, lang)
            print(_stats_line(stats, h))
        elif cmd == "verify":
            r = api.verify(args.document, _read_text(args.text), args.output, lang)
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
