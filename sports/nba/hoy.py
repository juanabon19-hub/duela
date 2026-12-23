from sports.nba.mercado import draft,blocked,references,numeric_id
import csv, math, re, json
from pathlib import Path
from collections import defaultdict
from datetime import timedelta,datetime
from core.datos import N,MX,ET,now,iso,items,require,season

ESPN="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
ALIAS={"GS":"GSW","WSH":"WAS","SA":"SAS","NY":"NYK","NO":"NOP","UTAH":"UTA","PHO":"PHX","BRK":"BKN","CHA":"CHA","CHH":"CHA"}
# Coordenadas aproximadas de la ciudad local. Se omiten sedes neutrales.
LOC=dict(zip("ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split(),
[(33.75,-84.39),(42.36,-71.06),(40.68,-73.98),(35.23,-80.84),(41.88,-87.63),(41.5,-81.69),(32.78,-96.8),(39.74,-104.99),(42.33,-83.05),(37.77,-122.42),(29.76,-95.37),(39.77,-86.16),(33.96,-118.35),(34.05,-118.24),(35.15,-90.05),(25.76,-80.19),(43.04,-87.91),(44.98,-93.27),(29.95,-90.07),(40.75,-73.99),(35.47,-97.52),(28.54,-81.38),(39.95,-75.17),(33.45,-112.07),(45.52,-122.68),(38.58,-121.49),(29.42,-98.49),(43.65,-79.38),(40.76,-111.89),(38.9,-77.04)]))
def code(v):
    return ALIAS.get(v,v)
def km(a,b):
    if a not in LOC or b not in LOC:
        return None
    x,y,u,v=map(math.radians,(*LOC[a],*LOC[b]))
    return round(2*N["km_radio"]*math.asin(math.sqrt(math.sin((x-u)/2)**2+math.cos(x)*math.cos(u)*math.sin((y-v)/2)**2)))

def schedule(path,today):
    rows=[]; seen=set()
    for block in items(path,"gameDates"):
        for g in block["games"]:
            if not g.get("gameDateTimeUTC"):
                continue
            utc=iso(g["gameDateTimeUTC"])
            d=utc.astimezone(MX).date()
            if season(d)!=season(today):
                continue
            a,h=[g[k]["teamTricode"] for k in ("awayTeam","homeTeam")]
            if not a or not h or "TBD" in (a,h):
                continue
            key=(str(d),a,h)
            require(key not in seen and g["gameId"] not in seen,"Calendario duplicado")
            seen.update((key,g["gameId"]))
            rows.append((g["gameId"],str(d),g["gameStatus"],utc.isoformat(),a,h,
                         "" if g.get("isNeutral") in (True,1,"1") else g.get("arenaCity","")))
    require(rows,"Calendario vacío o de otra temporada")
    return rows

def espn(path,today):
    res={}
    for e in json.loads(path.read_bytes())["events"]:
        if iso(e["date"]).astimezone(MX).date()!=today:
            continue
        comp=e["competitions"][0]
        teams={x["homeAway"]:x for x in comp["competitors"]}
        a,h=[code(teams[t]["team"]["abbreviation"]) for t in ("away","home")]
        require((a,h) not in res,"ESPN duplicado")
        odds=draft(comp.get("odds"))
        st={"pre":1,"in":2,"post":3}.get(e["status"]["type"]["state"],0)
        res[a,h]=dict(id=e["id"],utc=e["date"],estado=st,marcador=[teams[t].get("score") for t in ("away","home")] if st>1 else None,
            equipos={code(x["team"]["abbreviation"]):str(x["team"]["id"]) for x in teams.values() if numeric_id(x["team"].get("id"))},
            linea=odds)
    return res

def pdf(path,today):
    import pdfplumber
    from bisect import bisect_right
    data=defaultdict(list)
    day=match=team=cols=last=None
    with pdfplumber.open(path) as doc:
        for page in doc.pages:
            words=page.extract_words(x_tolerance=N["pdf_espacio_pt"])
            lines=defaultdict(list)
            for w in words:
                lines[round(w["top"])].append(w)
            skip=set()
            for y,ws in lines.items():
                heads={w["text"]:w["x0"] for w in ws}
                if {"Team","Matchup"}<=heads.keys():
                    player=next((heads[k] for k in ("Player","PlayerName") if k in heads),None)
                    status=next((heads[k] for k in ("Current","CurrentStatus","Status") if k in heads),None)
                    if player and status:
                        cols=[heads["Matchup"],heads["Team"],player,status,heads.get("Reason",page.width)]
                        skip.add(y)
                compact="".join(w["text"] for w in sorted(ws,key=lambda w:w["x0"])).lower()
                if compact.startswith("injuryreport:") or re.fullmatch(r"page\d+of\d+",compact):
                    skip.add(y)
            if not cols:
                continue
            edges=sorted({round(e["top"],1) for e in getattr(page,"horizontal_edges",[]) if e["x0"]<cols[2]<e["x1"]})
            rows=defaultdict(list)
            for y,ws in lines.items():
                if y not in skip:
                    rows[bisect_right(edges,y) if edges else y].extend(ws)
            for key in sorted(rows):
                fields=[""]*6
                for w in sorted(rows[key],key=lambda x:(round(x["top"]),x["x0"])):
                    i=sum(w["x0"]>=x-N["pdf_margen_pt"] for x in cols)
                    fields[i]+=" "+w["text"]
                when,m,t,p,s,r=[x.strip() for x in fields]
                dt=re.search(r"\d{1,2}/\d{1,2}/\d{2,4}",when)
                if dt:
                    day=datetime.strptime(dt[0],"%m/%d/%Y" if len(dt[0].split("/")[-1])==4 else "%m/%d/%y").date()
                    match=team=last=None
                if "@" in m:
                    match=m.replace(" ","")
                    team=last=None
                if day!=today or not match:
                    continue
                if t:
                    team=t
                    last=None
                if not team:
                    continue
                if "NOTYETSUBMITTED" in re.sub(r"\s+","","".join(fields)).upper():
                    data[match].append([team,"","Pendiente",""])
                    last=None
                elif p and s in ("Out","Doubtful","Questionable","Probable","Available"):
                    last=[team,p,s,r]
                    data[match].append(last)
                elif r and not any((when,m,t,p,s)) and last:
                    last[3]=(last[3]+" "+r).strip()
    require(data,"Sin filas verificables para hoy")
    return dict(data)

def injuries(f,today):
    eastern=now().astimezone(ET)
    step=N["vigencia_min"]
    start=eastern.replace(minute=eastern.minute//step*step,second=0,microsecond=0)
    for i in range(N["intentos_pdf"]):
        t=start-timedelta(minutes=i*step)
        suffix="AM" if t.hour<12 else "PM"
        url=t.strftime("https://official.nba.com/referee/injury/Injury-Report_%Y-%m-%d_%I_%M")+suffix+".pdf"
        try:
            return f.get("PDF NBA "+t.strftime("%H:%M ET"),url,lambda p:pdf(p,today))
        except Exception as e:
            if "HTTP 403" in str(e) or "HTTP 429" in str(e):
                break
    return {}

def availability(entries):
    from collections import Counter
    labels={"Out":"baja","Available":"disponible","Questionable":"en duda","Doubtful":"dudoso","Probable":"probable","Pendiente":"reporte pendiente"}
    return {t:dict(Counter(labels[s] for team,_,s,_ in entries if team==t)) for t in dict.fromkeys(x[0] for x in entries)}

def manual(today):
    folder=Path("privado")
    folder.mkdir(exist_ok=True)
    path=folder/"correcciones.csv"
    if not path.exists():
        path.write_text("fecha,partido,tipo,jugador,valor,momio\n",encoding="utf8")
    out=defaultdict(list)
    with path.open(encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            if row["fecha"]==str(today) and row["tipo"] in ("lesion","linea"):
                out[row["partido"]].append(row)
    return out

def snapshot(f,today):
    c=f.con
    def store(name,obj,stamp=None):
        with c:
            c.execute("insert or ignore into cortes values(?,?,?,?)",(str(today),name,stamp or now().isoformat(),json.dumps(obj,ensure_ascii=False)))
    def previous(name):
        r=c.execute("select contenido from cortes where fecha=? and fuente=? order by utc desc limit 1",(str(today),name)).fetchone()
        return json.loads(r[0]) if r else None
    def read(label,url,parse,ttl=None):
        try:
            return f.get(label,url,parse,ttl)
        except Exception:
            return None
    cal=read("Calendario NBA","https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",lambda p:schedule(p,today))
    if cal:
        with c:
            c.executemany("replace into agenda values(?,?,?,?,?,?,?)",cal)
    if cal:
        with c:
            keep={r[0] for r in cal if r[1]==str(today)}
            for (gid,) in c.execute("select id from agenda where fecha=?",(str(today),)).fetchall():
                if gid not in keep:
                    c.execute("delete from agenda where id=?",(gid,))
    rows=c.execute("select * from agenda where fecha=? order by utc",(str(today),)).fetchall()
    if not cal and rows:
        f.estado["Archivo NBA"]="Vencido · última agenda guardada"
    e=read("ESPN",ESPN+"scoreboard?dates="+today.strftime("%Y%m%d"),lambda p:espn(p,today))
    if e is not None:
        store("ESPN",{a+"@"+h:x for (a,h),x in e.items()},f.last["ESPN"])
    e=e or {}
    from sports.nba.sdv import IDS
    ids={v:str(k) for k,v in IDS.items()}
    ids.update({k:v for game in e.values() for k,v in game["equipos"].items()})
    keys={(r[4],r[5]):r for r in rows}
    for (a,h),event in e.items():
        keys.setdefault((a,h),(None,str(today),event["estado"],event["utc"],a,h,""))
    fresh_nba=bool(cal) and not f.estado.get("Calendario NBA","").startswith("Vencida")
    fresh_espn=bool(e) and not f.estado.get("ESPN","").startswith("Vencida")
    fallback=False
    alt_scores={}
    if not fresh_nba and not fresh_espn:
        from sports.nba.respaldo import secondary
        alt_ok=secondary(f,season(today),True)
        alt_rows=c.execute("select visita,local,utc,pv,pl from alterno where fecha=?",(str(today),)).fetchall()
        if alt_rows and (alt_ok or not keys):
            fallback=True
            keys={}
            for a,h,t,pv,pl in alt_rows:
                keys[a,h]=(None,str(today),1 if iso(t)>now() else 0,t,a,h,"")
                if pv is not None:
                    alt_scores[a,h]=[pv,pl]
    official=injuries(f,today) if keys else {}
    if official:
        store("PDF",official)
    pdf_old=False
    if keys and not official:
        official=previous("PDF") or {}
        pdf_old=bool(official)
        if pdf_old:
            f.estado["PDF guardado"]="Vencido · último reporte de la fecha"
    inj=read("Lesiones ESPN",ESPN+"injuries",lambda p:json.loads(p.read_bytes())["injuries"]) if keys else None
    if f.estado.get("Lesiones ESPN","").startswith("Vencida"):
        inj=None
    if inj:
        store("Lesiones ESPN",inj,f.last["Lesiones ESPN"])
    try:
        corrections=manual(today)
        store("Manual",corrections)
    except Exception:
        corrections={}
        f.estado["Captura local"]="Formato CSV incorrecto"
    squads={}
    teams_today={team for pair in keys for team in pair}
    paused=blocked(f,"ESPN") and blocked(f,"Lesiones ESPN")
    for t in sorted(teams_today & ids.keys()):
        if paused:
            break
        id_=ids[t]
        roster=read("Plantilla "+t,ESPN+"teams/"+id_+"/roster",lambda p:json.loads(p.read_bytes())["athletes"],N["plantilla_min"])
        paused=blocked(f,"Plantilla "+t)
        if isinstance(roster,list) and roster and not f.estado.get("Plantilla "+t,"").startswith("Vencida"):
            squads[t]=len(roster)
            store("Plantilla "+t,roster,f.last["Plantilla "+t])
    local_view={}
    games=[]
    for (a,h),(gid,d,state,utc,_,_,venue) in sorted(keys.items(),key=lambda v:v[1][3]):
        label=a+"@"+h
        event=e.get((a,h),{}) if fresh_espn else {}
        entries=official.get(label,[])
        teams={r[0] for r in entries}
        pending=any(x[2]=="Pendiente" for x in entries)
        report="PDF recibido" if len(teams)==2 and not pending else "Reporte oficial incompleto"
        if report!="PDF recibido" and isinstance(inj,list):
            alt=[]
            for v in inj:
                if not isinstance(v,dict) or not v.get("injuries"):
                    continue
                team=v["team"] if isinstance(v.get("team"),dict) else v
                if code(team.get("abbreviation")) in (a,h) or str(team.get("id")) in (ids.get(a),ids.get(h)):
                    alt.append(v)
            if alt:
                report+=" · ESPN disponible"
                store("Respaldo "+label,alt)
        if entries and pdf_old:
            report="Reporte guardado · vencido"
        context=[]
        for team in (a,h):
            old=c.execute("select fecha,local,sede from agenda where (local=? or visita=?) and fecha<? and estado=3 order by fecha desc limit 1",(team,team,d)).fetchone()
            rest=dist=None
            if old:
                rest=(today-datetime.fromisoformat(old[0]).date()).days-1
                dist=km(old[1],h) if venue and old[2] else None
            context.append(dict(equipo=team,descanso=rest,km=dist,plantilla=squads.get(team)))
        # El consolidado de capturas solo se persiste en el equipo.
        local_view[label]={"lesiones":list(entries),"linea":event.get("linea",{}),"manual":[]}
        for corr in corrections.get(label,[]):
            if corr["tipo"]=="lesion":
                local_view[label]["lesiones"]=[x for x in local_view[label]["lesiones"] if x[1]!=corr["jugador"]]
                local_view[label]["lesiones"].append(["Manual",corr["jugador"],corr["valor"],""])
            elif corr["tipo"]=="linea":
                local_view[label]["linea"]={"valor":corr["valor"],"momio":corr["momio"],"jugador":corr["jugador"],"fuente":"Manual"}
            local_view[label]["manual"].append(corr)
        local=c.execute("select pv,pl from partidos where id=?",(gid,)).fetchone()
        games.append(dict(partido=label,utc=utc,estado=event.get("estado",state),fuente="Fixture Download" if fallback else ("NBA" if gid else "ESPN"),
            marcador=local or event.get("marcador") or alt_scores.get((a,h)),acta=bool(local),reporte=report,
            disponibilidad=availability(entries),lesiones=sum(bool(x[1]) for x in entries),contexto=context,linea=event.get("linea",{})))
    stale=not (fresh_nba or fresh_espn or (fallback and alt_ok))
    if games:
        references(f,today,games,e,read,store,previous,now,stale)
        for game in games:
            item=local_view[game["partido"]]
            if item["linea"].get("fuente")!="Manual":
                item["linea"]={} if game["linea_vencida"] else game["linea"]
        store("Consolidado privado",local_view)
        f.estado["Plantillas ESPN"]=f"{len(squads)} de {len(teams_today)} confirmadas"+(" · consulta pausada por rechazo HTTP" if paused else "")
    elif stale:
        games=previous("Jornada") or []
        for g in games:
            g.update(linea_vencida=bool(g["linea"]),estado_linea="Calendario vencido")
    if fallback:
        f.estado["Calendario de respaldo"]="Solo horarios y marcadores disponibles · sin actas"
    if not stale:
        store("Jornada",games)
    return dict(fecha=str(today),partidos=games,vencido=stale,lecturas=dict(f.last))
