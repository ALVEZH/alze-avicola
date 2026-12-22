"""recorrer_recorrido.py BASE SALIDA HOJA (fase 6, 22-dic-2026) — recorre el «¿Cómo se usa?» de la hoja en un navegador real, paso por paso.
Comprueba: se abre solo la primera vez; cada paso se para en su lugar (o al centro si no existe) y la caja cabe en la
ventana; al cerrar no vuelve a abrirse solo; el botón lo abre; Esc lo cierra; 0 errores de consola. Escritorio y celular.
Los tokens salen de tokens.env junto a este archivo y no se imprimen."""
import os, sys
from playwright.sync_api import sync_playwright

aqui = os.path.dirname(os.path.abspath(__file__))
# Las llaves de sesión del ensayo: TOKENS_ENV o tokens.env junto a este archivo (nunca en git).
tok = dict(l.strip().split("=", 1) for l in open(os.environ.get("TOKENS_ENV") or os.path.join(aqui, "tokens.env")) if "=" in l)
base, salida, hoja = sys.argv[1:4]
os.makedirs(salida, exist_ok=True)
fallas = []
with sync_playwright() as p:
    nav = p.chromium.launch()
    for nombre, ancho, alto, perfil in (("escritorio", 1400, 900, "OPER"), ("celular", 390, 844, "OPER"), ("consulta", 1400, 900, "CONS")):
        ctx = nav.new_context(viewport={"width": ancho, "height": alto}, color_scheme="light")
        ctx.add_cookies([{"name": "alze_sesion", "value": tok[perfil], "url": base}])
        pg = ctx.new_page(); errores = []
        pg.on("console", lambda m: errores.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errores.append(str(e)))
        r = pg.goto(f"{base}/validacion/{hoja}", wait_until="networkidle")
        pg.evaluate("document.querySelectorAll('#pf').forEach(e=>e.classList.add('oculta'))")
        abierto = pg.is_visible("#rg")
        print(f"[{nombre}] {r.status} · se abrió solo la primera vez: {abierto}")
        if not abierto: fallas.append(f"{nombre}: no se abrió solo")
        n = 0
        while pg.is_visible("#rg") and n < 12:
            n += 1
            d = pg.evaluate("""()=>{const c=document.getElementById('rg'), r=c.getBoundingClientRect(), f=document.querySelector('.rg-foco');
              const fr=f?f.getBoundingClientRect():null;
              return {paso:document.getElementById('rg-paso').textContent, titulo:document.getElementById('rg-titulo').textContent,
                donde:c.dataset.donde, lugar:c.dataset.lugar, foco:f?(f.id||f.className.split(' ')[0]||f.tagName):null,
                cabe: r.left>=0 && r.top>=0 && r.right<=innerWidth+1 && r.bottom<=innerHeight+1,
                foco_visible: fr? (fr.bottom>0 && fr.top<innerHeight):null,
                tapa: fr? !(r.bottom<=fr.top || r.top>=fr.bottom || r.right<=fr.left || r.left>=fr.right):null,
                chips: document.querySelectorAll('#rg-texto .rg-chip').length,
                texto: document.getElementById('rg-texto').textContent.slice(0,70),
                existe: (({faltan:['#dato-faltan'],colores:['.leyenda-marcas'],casilla:['td.duda','.nota-bloque.duda'],
                  foto:['#btnfoto','.barra-cotejo button[disabled]'],historia:['#ayuda-historia'],
                  firma:['#candado','#ciego','#dictamen']})[c.dataset.donde]||[]).some(s=>[...document.querySelectorAll(s)].some(e=>e.offsetParent!==null))}}""")
            print(f"  {d['paso']:<12} {d['titulo'][:38]:<38} donde={d['donde']:<8} lugar={d['lugar']} foco={d['foco']} cabe={d['cabe']} foco_visible={d['foco_visible']} tapa_el_foco={d['tapa']} chips={d['chips']}")
            if not d["cabe"]: fallas.append(f"{nombre} {d['paso']}: la caja no cabe en la ventana")
            # Un paso sale al centro sólo si su lugar no existe en esta hoja (p. ej. Consulta no tiene sección de firma).
            if d["donde"] != "centro" and d["lugar"] != "si" and d["existe"]: fallas.append(f"{nombre} {d['paso']}: su lugar existe y no se paró en él ({d['donde']})")
            if d["donde"] != "centro" and d["lugar"] != "si" and not d["existe"]: print(f"    (su lugar «{d['donde']}» no existe en esta hoja para este perfil: sale al centro, como está diseñado)")
            if d["lugar"] == "si" and not d["foco_visible"]: fallas.append(f"{nombre} {d['paso']}: el lugar no quedó a la vista")
            if "{" in d["texto"] or "**" in d["texto"]: fallas.append(f"{nombre} {d['paso']}: marcador sin pintar")
            pg.screenshot(path=os.path.join(salida, f"recorrido-{nombre}-{n}.png"))
            pg.click("#rg-sig"); pg.wait_for_timeout(150)
        pg.reload(wait_until="networkidle")
        otra_vez = pg.is_visible("#rg")
        print(f"  tras terminar y recargar, se abre solo otra vez: {otra_vez}")
        if otra_vez: fallas.append(f"{nombre}: se vuelve a abrir solo después de verlo")
        pg.click("#btnrecorrido"); pg.wait_for_timeout(150)
        con_boton = pg.is_visible("#rg")
        pg.keyboard.press("Escape"); pg.wait_for_timeout(100)
        print(f"  el botón lo abre: {con_boton} · Esc lo cierra: {not pg.is_visible('#rg')} · errores de consola: {len(errores)} {errores[:2]}")
        if not con_boton: fallas.append(f"{nombre}: el botón no lo abre")
        if pg.is_visible("#rg"): fallas.append(f"{nombre}: Esc no lo cierra")
        if errores: fallas.append(f"{nombre}: {len(errores)} errores de consola")
        ctx.close()
    nav.close()
print("FALLAS:", len(fallas)); [print("  -", f) for f in fallas]
sys.exit(1 if fallas else 0)
