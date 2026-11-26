"""Baut site/index.html aus dashboard/index.html (gemeinsamer Inhalt) und der Website-Huelle."""
import os, re
here = os.path.dirname(os.path.abspath(__file__))
body = open(os.path.join(here, "dashboard/index.html"), encoding="utf-8").read()
body = re.sub(r'<meta name="dash-[^>]*>\n', "", body)
body = body.replace(" und sind unter „Quellen“ nachvollziehbar.", ".")
body = body.replace("Skript ausführen und Dateien neu hochladen, später automatisch jeden Sonntagabend.",
                    "Automatisch jeden Sonntagabend über GitHub Actions; die Website wird danach neu veröffentlicht.")
head = open(os.path.join(here, "site_shell_head.html"), encoding="utf-8").read()
foot = open(os.path.join(here, "site_shell_foot.html"), encoding="utf-8").read()
open(os.path.join(here, "site/index.html"), "w", encoding="utf-8").write(head + body + foot)
print("site/index.html gebaut")
