"""Web-to-Table sobre documentos: busca adaptativa por célula, fusão por código, procedência (excalidraw-as-code)."""
from excalidraw_lib import Diagram

d = Diagram("Preencher tabela tipada a partir de documentos, com fonte por célula")

schema = d.box("Schema tipado\ntipo, unidade,\ndescrição, resolver", 40, 140, w=200, h=100, color="blue")
ents = d.box("Lista de entidades\n(linhas)", 40, 300, w=200, color="blue")
wiki = d.box("Wiki / ontologia:\nescolhe tema e docs", 40, 480, w=200, h=100, color="violet")

d.group("Por entidade: pipeline adaptativo (P3)", 300, 100, 1020, 580)
search = d.box("1. Busca por entidade\ntodos os atributos", 360, 160, w=200, color="violet")
match = d.box("Matching + extração\nsó evidência, JSON", 680, 160, w=200, color="orange")
suff = d.box("Evidência suficiente?\n3+ candidatos, fonte\nforte ou recente", 1000, 160, w=220, h=100, color="yellow")
qgen = d.box("2. LLM escreve a query\nda célula (decompõe\nmulti-hop)", 680, 340, w=200, h=100, color="orange", size=16)
fuse = d.box("Fusão por código\nvoto ou mais recente;\ndesempate: autoridade", 1000, 340, w=220, h=100, color="green", size=16)
budget = d.box("Orçamento: até 6 buscas\npor entidade, 2 por nível", 360, 340, w=220, h=80, color="gray", size=16)
table = d.box("Tabela Delta tipada\nvalor + fontes +\nconfiança por célula", 1000, 500, w=220, h=100, color="green", size=16)
review = d.box("Fila de revisão:\nbaixa confiança ou\nvalor derivado", 640, 500, w=220, h=100, color="red", size=16)

d.arrow(schema, search)
d.arrow(ents, search)
d.arrow(wiki, search, "restringe docs", dashed=True)
d.arrow(search, match)
d.arrow(match, suff, "candidatos")
d.arrow(suff, fuse, "sim")
d.arrow(suff, qgen, "não")
d.arrow(qgen, match, "nova busca", dashed=True)
d.arrow(fuse, table, "célula")
d.arrow(table, review, "audita", dashed=True)
d.note("Sem evidência a célula fica vazia (null): nada de chute", 360, 640)
d.save("web_to_table.excalidraw")
