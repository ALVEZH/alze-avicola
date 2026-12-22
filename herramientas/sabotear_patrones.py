"""
Siembra un defecto por regla en app/patrones.py, corre pruebas/test_patrones_reglas.py y exige que falle cada vez.
Restaura el archivo y comprueba que quedó idéntico (huella). Sale con 1 si alguna siembra pasó callada.

    python -X utf8 herramientas/sabotear_patrones.py <carpeta del repositorio>

Una regla que nunca ha gritado no cuenta como control (plan de alertas, fase 4).
"""
import hashlib, subprocess, sys
RAIZ = sys.argv[1]
P = RAIZ + "/app/patrones.py"
CASOS = [
    ("P01 racha uno menos", "if n >= racha_min:", "if n >= racha_min - 1:"),
    ("P02 comparador roto", "if f[\"pct\"] <= med - caida:", "if f[\"pct\"] <= med - caida - 50:"),
    ("P03 sin piso de aves", "banda = med + max(k * _mad(previos), minimo)", "banda = med + 100"),
    ("P04 cuenta al revés", "if f[\"g\"] >= med * (1 + pct / 100.0):", "if f[\"g\"] <= med * (1 + pct / 100.0):"),
    ("P05 nombra la cuenta", "hechas desde una misma cuenta en esta sección", "hechas con la cuenta {por} en esta sección"),
    ("P06 ignora la ventana", "if (hasta - r[\"fecha\"]).days < dias:", "if True:"),
    ("P07 desde el inicio", "hueco, d = [], max(desde, min(fechas))", "hueco, d = [], desde"),
    ("P08 cuenta el 1 como redondo", "redondas = [r for r in rs if r[\"v\"] % 5 == 0]", "redondas = [r for r in rs if r[\"v\"] % 5 in (0, 1)]"),
    ("P09 sin mínimo de mortalidad", "if n >= dias and (campo == \"piezas\" or fs[i][campo] >= minimo_m):", "if n >= dias:"),
    ("P09 sin revisar el hueco", "and (fs[j + 1][\"fecha\"] - fs[j][\"fecha\"]).days <= 2):", "):"),
    ("P07 cuenta la caída general", "if d <= hasta and d not in fechas and d not in caidos:", "if d <= hasta and d not in fechas:"),
    ("P10 sin mínimo de hojas", "if h >= minimo}", "if h >= 0}"),
    ("texto acusa", "f\"{n} hojas seguidas con el TOTAL escrito", "f\"Posible robo: {n} hojas seguidas con el TOTAL escrito"),
]
orig = open(P, "rb").read()
h0 = hashlib.sha256(orig).hexdigest()
malos = 0
try:
    for nombre, a, b in CASOS:
        s = orig.decode("utf-8")
        assert s.count(a) == 1, f"ancla no única: {nombre}"
        open(P, "wb").write(s.replace(a, b).encode("utf-8"))
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--noconftest",
                            RAIZ + "/pruebas/test_patrones_reglas.py"], capture_output=True, text=True, encoding="utf-8", errors="replace", env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
        ult = (r.stdout.strip().splitlines() or ["?"])[-1]
        grito = r.returncode != 0
        malos += 0 if grito else 1
        print(f"{'GRITÓ ' if grito else 'CALLÓ '} {nombre:32s} {ult}")
finally:
    open(P, "wb").write(orig)
print("restaurado idéntico:", hashlib.sha256(open(P, "rb").read()).hexdigest() == h0)
sys.exit(1 if malos else 0)
