"""Wiki compilada: estrutura na ingestão, navegação na pergunta (excalidraw-as-code)."""
from excalidraw_lib import Diagram

d = Diagram("Wiki compilada + chunks brutos: estrutura na ingestão, detalhe na pergunta")

d.group("Na ingestão (uma vez; refaz quando a fonte muda)", 20, 100, 1280, 280)
raw = d.box("Documentos brutos\n(Delta / Volume)", 40, 160, w=200, color="blue")
comp = d.box("LLM compila\numa página por tema", 340, 160, w=200, color="orange")
wiki = d.box("Wiki: páginas de conceito\nlinks [[tema]] e\ncitações [src:doc]", 640, 160, w=240, color="green")
idx = d.box("index\n1 linha por página", 1000, 160, w=200, color="green")
lint = d.box("Lint: links, citações,\nnúmeros fora da fonte", 640, 280, w=240, h=70, color="teal")

d.group("Na pergunta (mesmo orçamento de tokens do RAG)", 20, 440, 1280, 300)
q = d.box("Pergunta", 40, 520, w=200, color="gray")
nav = d.box("Navega: lê o index e\nabre 1 a 3 páginas", 340, 520, w=220, color="orange")
pages = d.box("Páginas lidas\n(estrutura + citações)", 700, 520, w=200, color="green")
fetch = d.box("Busca híbrida só nos\ndocs citados:\nchunks brutos", 1040, 520, w=220, h=100, color="violet")
ev = d.box("Checagens:\nfato no contexto, citação\nválida, número na fonte", 660, 650, w=260, h=80, color="teal")
ans = d.box("Resposta com\ncitações [doc_id]", 1040, 650, w=220, h=70, color="blue")

d.arrow(raw, comp, "lê")
d.arrow(comp, wiki, "escreve")
d.arrow(wiki, idx, "resume")
d.arrow(wiki, lint, "valida", dashed=True)
d.arrow(q, nav)
d.arrow(idx, nav, "index", via=[(1100, 410), (450, 410)])
d.arrow(nav, pages, "read_page")
d.arrow(pages, fetch, "docs citados")
d.arrow(fetch, ans)
d.arrow(ans, ev, "mede", dashed=True)
d.note("A wiki escolhe QUAIS fontes entram; o chunk bruto traz o detalhe e a citação", 40, 760)
d.save("wiki_compilada.excalidraw")
