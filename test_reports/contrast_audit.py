"""Audit WCAG de contraste — balaie des pages publiques et remonte les textes sous-contrastés.

Ratio WCAG : AA normal = 4.5, AA large (>=18pt ou 14pt gras) = 3.0.
Un texte est sous-contrasté si son ratio effectif (couleur vs fond hérité) est sous le seuil.
"""
import asyncio, json, sys
from playwright.async_api import async_playwright

BASE = "https://oscop-platform-3.preview.emergentagent.com"
PAGES = ["/", "/tarifs", "/devenir-partenaire", "/particuliers", "/catalogue", "/encheres",
         "/connexion", "/pops", "/detaillant", "/investisseurs-privilege", "/legal"]

JS = r"""
() => {
  function lum(r,g,b){const f=c=>{c/=255;return c<=0.03928?c/12.92:Math.pow((c+0.055)/1.055,2.4)};return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b)}
  function parse(c){const m=c.match(/rgba?\(([\d.]+)[, ]+([\d.]+)[, ]+([\d.]+)(?:[, /]+([\d.]+))?\)/);return m?[+m[1],+m[2],+m[3],m[4]===undefined?1:+m[4]]:null}
  function blend(fg,bg){const a=fg[3]+bg[3]*(1-fg[3]);if(a===0)return[0,0,0,0];return[0,1,2].map(i=>(fg[i]*fg[3]+bg[i]*bg[3]*(1-fg[3]))/a).concat([a])}
  function bgOf(el){let e=el,stack=[];while(e&&e!==document.documentElement){const c=parse(getComputedStyle(e).backgroundColor);if(c&&c[3]>0)stack.push(c);e=e.parentElement}let base=[42,16,69,1];for(let i=stack.length-1;i>=0;i--)base=blend(stack[i],base);return base}
  const out=[];
  document.querySelectorAll('body *').forEach(el=>{
    const r=el.getBoundingClientRect();
    if(r.width<4||r.height<6)return;
    let txt='';el.childNodes.forEach(n=>{if(n.nodeType===3)txt+=n.textContent});
    txt=txt.trim();if(txt.length<2)return;
    const cs=getComputedStyle(el);if(cs.visibility==='hidden'||cs.display==='none'||+cs.opacity<0.6)return;
    const fg=parse(cs.color);if(!fg)return;
    const bg=bgOf(el);
    const fb=blend(fg,bg);
    const ratio=(lum(fb[0],fb[1],fb[2])+0.05)/(lum(bg[0],bg[1],bg[2])+0.05);
    const R=ratio>=1?ratio:1/ratio;
    const fs=parseFloat(cs.fontSize),bold=+cs.fontWeight>=700;
    const large=fs>=24||(fs>=18.66&&bold);
    const th=large?3:4.5;
    if(R<th)out.push({text:txt.slice(0,45),cls:(el.className||'').toString().slice(0,70),color:cs.color,ratio:+R.toFixed(2),th,tag:el.tagName});
  });
  return out.slice(0,40);
}
"""

async def main():
    report = {}
    async with async_playwright() as p:
        br = await p.chromium.launch()
        pg = await br.new_page(viewport={"width": 1920, "height": 800})
        for path in PAGES:
            try:
                await pg.goto(BASE + path, wait_until="domcontentloaded", timeout=20000)
                await pg.wait_for_timeout(2600)
                issues = await pg.evaluate(JS)
                # déduplique par (couleur, ratio)
                seen, uniq = set(), []
                for i in issues:
                    k = (i["color"], i["ratio"])
                    if k not in seen:
                        seen.add(k); uniq.append(i)
                report[path] = uniq
            except Exception as e:
                report[path] = [{"error": str(e)[:120]}]
        await br.close()
    print(json.dumps(report, ensure_ascii=False, indent=1))

asyncio.run(main())
