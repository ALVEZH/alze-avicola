import re, sys
sys.path.insert(0, "/opt/avicola/pruebas")
sys.path.insert(0, "/opt/avicola/app")
from test_bloque_a import entrar
c, _ = entrar("pr_oper")
html = c.get("/tablero").text
texto = re.sub(r"<[^>]+>", " ", html)
texto = re.sub(r"[ \t]+", " ", texto)
texto = re.sub(r"\n\s*\n+", "\n", texto)
i = texto.find("Tablero")
print(texto[i:i + 3000])
