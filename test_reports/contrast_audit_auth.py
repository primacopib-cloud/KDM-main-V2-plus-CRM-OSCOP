"""Audit WCAG de contraste — espaces authentifiés (admin, vendeur, acheteur, détaillant, PASS).

Améliore le calcul du fond : si un ancêtre a un dégradé ou une image de fond, on suppose
le fond dominant du thème (violet #2A1045) plutôt que le stacking alpha (qui sous-estime).
Ratio WCAG : AA normal = 4.5, AA large (>=18pt ou 14pt gras) = 3.0.
"""
import asyncio, json
from playwright.async_api import async_playwright

BASE = "https://oscop-platform-3.preview.emergentagent.com"
LOGIN_URL = BASE + "/connexion"
ADMIN_LOGIN_URL = BASE + "/admin/connexion"
CREDS = {"email": "detaillant-test@kdmarche.fr", "password": "Detaillant2026!"}
ADMIN_CREDS = {"email": "admin@kdmarche-oscop.fr", "password": "AdminKDM2025!"}
PAGES = [
    ("det", "/espace-detaillant"), ("det", "/pass"),
    ("admin", "/superadmin"), ("admin", "/espace-vendeur"),
]

JS = r"""
() => {
  function lum(r,g,b){const f=c=>{c/=255;return c<=0.03928?c/12.92:Math.pow((c+0.055)/1.055,2.4)};return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b)}
  function parse(c){const m=c.match(/rgba?\(([\d.]+)[, ]+([\d.]+)[, ]+([\d.]+)(?:[, /]+([\d.]+))?\)/);return m?[+m[1],+m[2],+m[3],m[4]===undefined?1:+m[4]]:null}
  function blend(fg,bg){const a=fg[3]+bg[3]*(1-fg[3]);if(a===0)return[0,0,0,0];return[0,1,2].map(i=>(fg[i]*fg[3]+bg[i]*bg[3]*(1-fg[3]))/a).concat([a])}
  // Couleur dominante d'un dégradé : moyenne des stops opaques, sinon null (dégradé transparent → fond parent)
  function gradColor(bg){
    if(!bg||!bg.includes('gradient'))return null;
    const cols=[];
    const re=/rgba?\(([^)]+)\)(?:\s+([\d.]+)%)?/g;let m;
    while((m=re.exec(bg))){const p=m[1].split(/[, ]+/).map(Number);if(p.length>=3&&p[3]!==0)cols.push(p)}
    if(!cols.length)return null;
    const n=cols.length;
    const r=cols.reduce((a,c)=>a+c[0],0)/n, g=cols.reduce((a,c)=>a+c[1],0)/n, b=cols.reduce((a,c)=>a+c[2],0)/n;
    const a=cols.reduce((a,c)=>a+(c[3]===undefined?1:c[3]),0)/n;
    return [Math.round(r),Math.round(g),Math.round(b),a];
  }
  function bgOf(el){
    let e=el,layers=[];
    while(e&&e!==document.documentElement){
      const cs=getComputedStyle(e);
      const bgImg=cs.backgroundImage;
      if(bgImg&&bgImg.includes('gradient')){const g=gradColor(bgImg);if(g)layers.push(g)}
      if(bgImg&&bgImg.includes('url('))layers.push([42,16,69,1]); // image → fond thème approximé
      const c=parse(cs.backgroundColor);if(c&&c[3]>0)layers.push(c);
      e=e.parentElement;
    }
    let base=[42,16,69,1]; // fond racine thème violet
    for(let i=layers.length-1;i>=0;i--)base=blend(layers[i],base);
    return base;
  }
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
  return out.slice(0,50);
}
"""

async def login(page, url, email, password):
    await page.goto(url, wait_until="domcontentloaded", timeout=20000)
    await page.wait_for_timeout(2500)
    try:
        await page.fill('input[type="email"]', email, timeout=5000)
        await page.fill('input[type="password"]', password, timeout=5000)
        await page.keyboard.press('Enter')
        await page.wait_for_timeout(7000)
    except Exception as e:
        print("login skip:", e)

async def main():
    report = {}
    async with async_playwright() as p:
        br = await p.chromium.launch()
        # session détaillant
        pg = await br.new_page(viewport={"width": 1920, "height": 800})
        await login(pg, LOGIN_URL, CREDS["email"], CREDS["password"])
        # session admin (nouvelle page partage le storage)
        pg2 = await br.new_page(viewport={"width": 1920, "height": 800})
        await login(pg2, ADMIN_LOGIN_URL, ADMIN_CREDS["email"], ADMIN_CREDS["password"])

        for role, path in PAGES:
            page = pg if role == "det" else pg2
            key = f"{role}:{path}"
            try:
                await page.goto(BASE + path, wait_until="domcontentloaded", timeout=20000)
                await page.wait_for_timeout(3500)
                issues = await page.evaluate(JS)
                seen, uniq = set(), []
                for i in issues:
                    k = (i["color"], i["ratio"], i["text"][:20])
                    if k not in seen:
                        seen.add(k); uniq.append(i)
                report[key] = uniq
            except Exception as e:
                report[key] = [{"error": str(e)[:120]}]
        await br.close()
    print(json.dumps(report, ensure_ascii=False, indent=1))

asyncio.run(main())
