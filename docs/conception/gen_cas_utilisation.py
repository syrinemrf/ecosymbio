import html
def esc(s): return html.escape(s)
def actor(x,y,label,dash=False):
    st='stroke="#333" stroke-width="2" fill="none"'+(' stroke-dasharray="5 4"' if dash else '')
    lines=label.split("|")
    t="".join(f'<text x="{x}" y="{y+62+14*i}" text-anchor="middle" font-size="13" fill="#222">{esc(l)}</text>' for i,l in enumerate(lines))
    return (f'<circle cx="{x}" cy="{y}" r="11" {st}/><line x1="{x}" y1="{y+11}" x2="{x}" y2="{y+38}" {st}/>'
            f'<line x1="{x-18}" y1="{y+22}" x2="{x+18}" y2="{y+22}" {st}/><line x1="{x}" y1="{y+38}" x2="{x-14}" y2="{y+56}" {st}/>'
            f'<line x1="{x}" y1="{y+38}" x2="{x+14}" y2="{y+56}" {st}/>'+t)
def uc(cx,cy,label,w=250,h=44):
    lines=label.split("|")
    t="".join(f'<text x="{cx}" y="{cy+4-(len(lines)-1)*7+14*i}" text-anchor="middle" font-size="13" fill="#222">{esc(l)}</text>' for i,l in enumerate(lines))
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{w/2}" ry="{h/2}" fill="#eef0ff" stroke="#6b5bd2" stroke-width="1.5"/>'+t
def line(x1,y1,x2,y2,dash=False,arrow=False,label=None,color="#444"):
    s=f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="1.4"'+(' stroke-dasharray="6 4"' if dash else '')+(' marker-end="url(#a)"' if arrow else '')+'/>'
    if label: s+=f'<text x="{(x1+x2)/2+6}" y="{(y1+y2)/2-4}" font-size="11" fill="#555" font-style="italic">{esc(label)}</text>'
    return s
def wrap(w,h,body,title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Helvetica,Arial,sans-serif">'
      '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L10 5L0 10z" fill="#444"/></marker></defs>'
      f'<rect width="{w}" height="{h}" fill="white"/>'+body+'</svg>')
# --- A : portail
W,H=860,560
b='<rect x="190" y="20" width="470" height="520" fill="#fffef0" stroke="#aaa" rx="6"/><text x="425" y="42" text-anchor="middle" font-size="14" font-weight="bold" fill="#444">Portail entreprise EcoSymbio</text>'
ucs=["Declarer un surplus","Declarer un besoin","Publier ou annuler une annonce","Consulter les opportunites|et l'explication du score","Repondre : interesse, accepte, refuse","Confirmer la realisation de l'echange","Suivre mon impact (dechets, valeur, CO2e)"]
ys=[85+i*70 for i in range(7)]
ax,ay=90,260
for y in ys: b+=line(ax+18,ay+22,300,y,False)
for y,l in zip(ys,ucs): b+=uc(425,y,l)
b+=actor(ax,ay,"Entreprise membre|(utilisateur portail)")
ex,ey=775,150
for y in ys[:2]+[ys[3]]: b+=line(ex-18,ey+22,550,y,True)
b+=actor(ex,ey,"ERP externe|(prevu : API, CSV, MCP)",dash=True)
b+=f'<ellipse cx="425" cy="{ys[2]+0}" rx="0" ry="0"/>'
open('02a_cas_utilisation_portail.svg','w').write(wrap(W,H,b,""))
# --- B : back office + moteur
W,H=980,520
b='<rect x="170" y="20" width="640" height="480" fill="#fffef0" stroke="#aaa" rx="6"/><text x="490" y="42" text-anchor="middle" font-size="14" font-weight="bold" fill="#444">Back-office Odoo et moteur de mise en relation</text>'
adm=["Gerer le catalogue|(matieres, taxonomie, compatibilites)","Gerer les facteurs d'emission|et leurs sources","Regler les poids et les seuils du moteur","Verifier les entreprises membres","Charger le jeu de demonstration","Lancer le moteur et consulter|les executions"]
ys=[90+i*72 for i in range(6)]
ax,ay=80,230
for y in ys: b+=line(ax+18,ay+22,255,y)
for y,l in zip(ys,adm): b+=uc(340,y,l,w=300,h=50)
eng=["Eliminer les paires impossibles","Calculer le score multicritere","Estimer le CO2 evite","Creer ou mettre a jour|les opportunites"]
ey_=[150,240,330,420]
for y,l in zip(ey_,eng): b+=uc(655,y,l,w=230,h=46)
for i in range(3): b+=line(655,ey_[i]+23,655,ey_[i+1]-23,True,True)
b+=line(480,ys[5]-8,540,ey_[0]+10,True,True,"include")
b+=actor(ax,ay,"Administrateur|EcoSymbio")
sx,sy=900,400
b+=line(sx-18,sy+22,490,ys[5]+4,False)
b+=actor(sx,sy,"Planificateur Odoo|(cron quotidien)")
open('02b_cas_utilisation_admin.svg','w').write(wrap(W,H,b,""))
