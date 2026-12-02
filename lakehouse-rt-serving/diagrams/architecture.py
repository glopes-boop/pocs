"""Architecture sketch for the Lakehouse//RT serving POC (generates architecture.excalidraw)."""
from excalidraw_lib import Diagram

d = Diagram("POC: Lakehouse//RT serving + skills")

# groups first (they sit behind the boxes)
d.group("Unity Catalog (governed)", 700, 80, 300, 480)
d.group("Track B: skill governance", 1120, 80, 300, 480)

# clients
load = d.box("load_test.py\nramp 1 to 300", 40, 180, color="blue")
fresh = d.box("freshness_test.py\nINSERT on writer,\npoll on RT", 40, 420, color="blue")

# serving warehouses
rt = d.box("Lakehouse//RT\nwarehouse", 380, 100, color="violet")
base = d.box("Serverless SQL\nwarehouse (baseline)", 380, 260, color="gray")
writer = d.box("Serverless SQL\nwarehouse (writer)", 380, 420, color="gray")

# UC tables
tables = d.box("Managed Delta tables\n(liquid clustering)", 740, 180, w=240, color="green")
probe = d.box("freshness_probe\n(Delta table)", 740, 420, w=240, color="green")

# skills
reg = d.box("Skill in UC\ncatalog.schema.skill", 1180, 140, color="violet")
genie = d.box("Genie Code /\ncoding agent (ug)", 1180, 340, color="orange")

# observability (no arrows: read-out only)
sysT = d.box("system.query.history\nsystem.billing.usage", 380, 600, w=300, color="teal")

d.arrow(load, rt, "run A")
d.arrow(load, base, "run B")
d.arrow(fresh, writer, "INSERT")
d.arrow(rt, tables, "SELECT")
d.arrow(base, tables, "SELECT")
d.arrow(writer, probe, "commit")
d.arrow(genie, reg, "READ VOLUME")
d.note("RT is read-only + CTAS: writes go through the writer warehouse", 380, 530)
d.note("Latency and cost are read from the system tables", 720, 640)
d.save("architecture.excalidraw")
