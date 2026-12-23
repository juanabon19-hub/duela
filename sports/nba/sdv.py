"""Archivos públicos de SportsDataverse. Los ID de ESPN viven en tablas separadas."""
import csv
import math
import re
from pathlib import Path
from datetime import date
from core.datos import now,iso,N,season,require
from sports.nba.hoy import code,LOC
from sports.nba.respaldo import MAP

BASE="https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_nba_"
SETS={
 "equipos":("team_boxscores","team_box"),
 "jugadores":("player_boxscores","player_box"),
 "plantillas":("rosters","rosters"),
 "acciones":("pbp","play_by_play"),
}
IDS=dict(enumerate("ATL BOS NOP CHI CLE DAL DEN DET GSW HOU IND LAC LAL MIA MIL MIN BKN NYK ORL PHI PHX POR SAC SAS OKC UTA WAS TOR MEM CHA".split(),1))
def setup(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS sdv_fuentes(y INTEGER,t TEXT,exito TEXT,intento TEXT,fallo TEXT,n INTEGER,
        PRIMARY KEY(y,t));
    CREATE TABLE IF NOT EXISTS sdv_equipos(y INTEGER,g TEXT,fecha TEXT,equipo TEXT,lado TEXT,puntos INTEGER,tipo TEXT,
        PRIMARY KEY(y,g,equipo));
    CREATE TABLE IF NOT EXISTS sdv_jugadores(y INTEGER,g TEXT,fecha TEXT,equipo TEXT,p TEXT,nombre TEXT,seg REAL,
        pts INTEGER,reb INTEGER,ast INTEGER,t3 INTEGER,titular INTEGER, PRIMARY KEY(y,g,p));
    CREATE TABLE IF NOT EXISTS sdv_plantillas(y INTEGER,equipo TEXT,p TEXT,nombre TEXT,PRIMARY KEY(y,equipo,p));
    CREATE TABLE IF NOT EXISTS sdv_acciones(y INTEGER,g TEXT,n INTEGER,q INTEGER,reloj TEXT,pv INTEGER,pl INTEGER,
        equipo TEXT,p1 TEXT,p2 TEXT,tipo TEXT,accion TEXT,PRIMARY KEY(y,g,n));
    CREATE TABLE IF NOT EXISTS sdv_validos(y INTEGER,g TEXT,fecha TEXT,visita TEXT,local TEXT,pv INTEGER,pl INTEGER,
        PRIMARY KEY(y,g),UNIQUE(y,fecha,visita,local));
    CREATE TABLE IF NOT EXISTS sdv_minutos(y INTEGER,g TEXT,q INTEGER,p TEXT,seg REAL,PRIMARY KEY(y,g,q,p));
    CREATE TABLE IF NOT EXISTS sdv_cuartos(y INTEGER,g TEXT,q INTEGER,pv INTEGER,pl INTEGER,PRIMARY KEY(y,g,q));
    """)

def pick(row,*cols):
    for col in cols:
        s=(row.get(col) or "").strip()
        if s.lower() not in ("","na","nan","null","none","n/a"):
            return s
    return ""

def num(v):
    if not v:
        return None
    x=float(v)
    require(x>=0 and x.is_integer(),"Dato entero inválido")
    return int(x)

def seconds(v):
    if not v:
        return None
    if ":" in v:
        m,s=v.split(":")
        n=float(m)*60+float(s)
    else:
        n=float(v)*60
    require(math.isfinite(n) and n>=0,"Minutos inválidos")
    return n

def team(row):
    for name in ("team_abbreviation","team_abbrev","abbreviation","team_abbr","team_display_name","team_name","team"):
        s=pick(row,name)
        val=MAP.get(s.casefold(),code(s.upper()))
        if val in LOC:
            return val
    team_id=pick(row,"team_id")
    return IDS.get(int(team_id),"") if team_id.isdigit() else ""

def convert(t,y,r):
    if pick(r,"season") and num(r["season"])!=y:
        return
    g=pick(r,"game_id","event_id")
    if t!="plantillas" and not g:
        return
    if t=="acciones":
        q=num(pick(r,"period_number","period"))
        n=num(pick(r,"game_play_number","sequence_number","play_id","id"))
        if not q or n is None:
            return
        return (y,g,n,q,pick(r,"clock_display_value","clock"),num(pick(r,"away_score")),
                num(pick(r,"home_score")),pick(r,"team_id"),pick(r,"athlete_id_1"),pick(r,"athlete_id_2"),
                pick(r,"type_text"),pick(r,"text","short_description"))
    a=team(r)
    if not a:
        return
    p=pick(r,"athlete_id","player_id","id")
    name=pick(r,"athlete_display_name","athlete_full_name","full_name","display_name","player_name")
    if t=="plantillas":
        if p and name:
            return y,a,p,name
        return
    d=pick(r,"game_date","game_date_time")[:10]
    if not d or season(date.fromisoformat(d))!=y-1:
        return
    if t=="equipos":
        side=pick(r,"team_home_away","home_away").lower()
        pts=num(pick(r,"team_score","points"))
        if side in ("home","away") and pts is not None:
            return y,g,d,a,side,pts,pick(r,"season_type")
        return
    if not p or not name or pick(r,"did_not_play").lower() in ("true","1","t"):
        return
    pts=num(pick(r,"points","pts"))
    if pts is None:
        return
    return (y,g,d,a,p,name,seconds(pick(r,"minutes","min")),pts,
            num(pick(r,"rebounds","total_rebounds","reb")),num(pick(r,"assists","ast")),
            num(pick(r,"three_point_field_goals_made","three_pointers_made","fg3m")),
            int(pick(r,"starter").lower() in ("true","1","t")) if pick(r,"starter") else None)

def validate(c,y):
    c.execute("delete from sdv_minutos where y=?",(y,))
    c.execute("delete from sdv_cuartos where y=?",(y,))
    c.execute("delete from sdv_validos where y=?",(y,))
    c.execute("""WITH totals AS (
      SELECT g,fecha,equipo,sum(pts) pts FROM sdv_jugadores WHERE y=?
      GROUP BY g,fecha,equipo HAVING count(*)>=5 AND count(seg)=count(*) AND sum(seg)>0
    ), pairs AS (
      SELECT a.g,a.fecha,a.equipo visita,h.equipo local,a.puntos pv,h.puntos pl
      FROM sdv_equipos a JOIN sdv_equipos h ON a.y=h.y AND a.g=h.g AND a.fecha=h.fecha
      JOIN totals x ON x.g=a.g AND x.fecha=a.fecha AND x.equipo=a.equipo AND x.pts=a.puntos
      JOIN totals z ON z.g=h.g AND z.fecha=h.fecha AND z.equipo=h.equipo AND z.pts=h.puntos
      WHERE a.y=? AND a.lado='away' AND h.lado='home' AND a.puntos<>h.puntos
      AND (SELECT count(*) FROM sdv_equipos e WHERE e.y=a.y AND e.g=a.g)=2
      AND NOT EXISTS(SELECT 1 FROM sdv_jugadores j WHERE j.y=a.y AND j.g=a.g
                     AND (j.fecha<>a.fecha OR j.equipo NOT IN (a.equipo,h.equipo)))
    ) INSERT INTO sdv_validos SELECT ?,g,fecha,visita,local,pv,pl FROM pairs
      GROUP BY fecha,visita,local HAVING count(*)=1""",(y,y,y))
    # Solo se aceptan secuencias que terminan en el marcador de ambas cajas.
    ends=c.execute("""SELECT a.g,a.q,a.pv,a.pl,v.pv,v.pl FROM
       (SELECT g,q,max(n) n FROM sdv_acciones WHERE y=? AND pv IS NOT NULL AND pl IS NOT NULL GROUP BY g,q) e
       JOIN sdv_acciones a ON a.g=e.g AND a.n=e.n AND a.y=?
       JOIN sdv_validos v ON v.g=e.g AND v.y=a.y ORDER BY a.g,a.q""",(y,y))
    from itertools import groupby
    for g,seq in groupby(ends,lambda r:r[0]):
        rows=list(seq)
        if len(rows)<4 or rows[-1][2:4]!=rows[-1][4:]:
            continue
        points=[]
        x=z=0
        for i,(_,q,a,h,_,_) in enumerate(rows,1):
            if i!=q or a<x or h<z:
                break
            points.append((y,g,q,a-x,h-z))
            x,z=a,h
        else:
            c.executemany("insert into sdv_cuartos values(?,?,?,?,?)",points)
            rotations(c,y,g,len(points))

def ingest(c,path,t,y):
    require(t in SETS,"Serie no reconocida")
    table="sdv_"+t
    with path.open(encoding="utf-8-sig",newline="") as fd,c:
        reader=csv.reader(fd,strict=True)
        keys=[k.strip().lower() for k in next(reader,[])]
        require(keys and ("game_id" in keys or "event_id" in keys or t=="plantillas"),"Cabecera inesperada")
        before=c.execute("select count(*) from sdv_validos where y=?",(y,)).fetchone()[0]
        previous_periods=c.execute("select count(*) from sdv_cuartos where y=?",(y,)).fetchone()[0]
        c.execute("delete from "+table+" where y=?",(y,))
        total=0
        sql=None
        for values in reader:
            if not values:
                continue
            require(len(values)==len(keys),"Fila incompleta en el archivo")
            row=convert(t,y,dict(zip(keys,values)))
            if row is None:
                continue
            if sql is None:
                sql="insert into "+table+" values("+",".join("?"*len(row))+")"
            c.execute(sql,row)
            total+=1
        require(total,"Archivo sin filas compatibles")
        old=c.execute("select n from sdv_fuentes where y=? and t=?",(y,t)).fetchone()
        require(not old or total>=(old[0] or 0),"Descarga más corta que la anterior")
        if t!="plantillas":
            validate(c,y)
            require(c.execute("select count(*) from sdv_validos where y=?",(y,)).fetchone()[0]>=before,"Se perderían partidos verificados")
            require(c.execute("select count(*) from sdv_cuartos where y=?",(y,)).fetchone()[0]>=previous_periods,"Se perderían cuartos verificados")
        stamp=now().isoformat()
        c.execute("replace into sdv_fuentes values(?,?,?,?,?,?)",(y,t,stamp,stamp,"",total))
    return total

def plan(c,today):
    current=season(today)+1
    years=list(range(current,current-N["temporadas"]-1,-1))
    for t,ys in [("plantillas",[current]),("cajas",years),("acciones",years)]:
        jobs=[]
        for y in ys:
            jobs=[]
            for kind in (("equipos","jugadores") if t=="cajas" else (t,)):
                row=c.execute("select exito,intento,fallo from sdv_fuentes where y=? and t=?",(y,kind)).fetchone()
                ttl=N["plantilla_min"] if y==current else N["archivo_dias"]*1440
                if row and (now()-iso(row[1])).total_seconds() < 60*(N["sdv_espera_min"] if row[2] else ttl):
                    continue
                jobs.append((kind,y,ttl))
            if jobs:
                yield jobs

def pull(f,today):
    c=f.con
    setup(c)
    for batch,jobs in enumerate(plan(c,today)):
        if batch>=N["sdv_grupos"]:
            break
        for t,y,ttl in jobs:
            tag,file=SETS[t]
            name=file+"_"+str(y)+".csv"
            label=f"SDV · {t} {y}"
            print("Archivo",name,flush=True)
            try:
                n=f.get(label,BASE+tag+"/"+name,lambda p:ingest(c,p,t,y),ttl,stale=False)
                f.estado[label]=str(n)+" filas"
            except Exception as exc:
                msg=f.estado.get(label) or type(exc).__name__
                with c:
                    c.execute("""insert into sdv_fuentes values(?,?,NULL,?,?,0)
                      on conflict(y,t) do update set intento=excluded.intento,fallo=excluded.fallo""",
                      (y,t,now().isoformat(),msg[:140]))
                if "HTTP 403" in msg or "HTTP 429" in msg:
                    return
        if jobs[0][0]=="acciones":
            break

def report(c,today,data):
    setup(c)
    current=season(today)+1
    sizes=dict(c.execute("select equipo,count(*) from sdv_plantillas where y=? group by equipo",(current,)))
    for game in data["partidos"]:
        for team_row in game["contexto"]:
            if not team_row["plantilla"] and team_row["equipo"] in sizes:
                team_row["plantilla"]=sizes[team_row["equipo"]]
                team_row["archivo"]=True
    data["sdv"]=[]
    for y in range(current,current-N["temporadas"]-1,-1):
        rows={t:[n,stamp,err] for t,n,stamp,err in c.execute("select t,n,exito,fallo from sdv_fuentes where y=?",(y,))}
        count=lambda sql:c.execute(sql,(y,)).fetchone()[0]
        data["sdv"].append(dict(fin=y,cajas=count("select count(*) from sdv_validos where y=?"),
            rotaciones=count("select count(distinct g) from sdv_minutos where y=?"),
            periodos=count("select count(*) from sdv_cuartos where y=? and q=4"),
            equipos=count("select count(distinct g) from sdv_equipos where y=?"),
            jugadores=rows.get("jugadores",(0,))[0],acciones=rows.get("acciones",(0,))[0],
            plantillas=rows.get("plantillas",(0,))[0],archivos=rows))

def rotations(c,y,g,periods):
    """Conserva solo reconstrucciones compatibles con cinco jugadores y el reloj."""
    from collections import Counter,defaultdict
    from unicodedata import normalize
    def key(name):
        return re.sub("[^a-z0-9]","",normalize("NFD",name.casefold()))
    players={p:(team,n,s,starter) for p,team,n,s,starter in c.execute(
        "select p,equipo,nombre,seg,titular from sdv_jugadores where y=? and g=?",(y,g))}
    names={key(v[1]):p for p,v in players.items()}
    if len(names)!=len(players):
        return
    events=defaultdict(list)
    for q,clock,p,typ,text in c.execute("select q,reloj,p1,tipo,accion from sdv_acciones where y=? and g=? order by n",(y,g)):
        if "substitution" in typ.lower() or "enters the game for" in text.lower():
            change=re.split(r"\s+enters (?:the )?game for\s+",text,flags=re.I)
            if len(change)!=2 or not clock:
                return
            incoming,outgoing=[names.get(key(v)) for v in change]
            if not incoming or not outgoing or players[incoming][0]!=players[outgoing][0]:
                return
            try:
                remaining=seconds(clock)
            except ValueError:
                return
            events[q].append((outgoing,incoming,remaining))
        elif p in players and not any(s in typ.lower() for s in ("technical","ejection","timeout")):
            events[q].append((p,None,None))
    minutes=Counter()
    for q in range(1,periods+1):
        length=720 if q<=4 else 300
        first={}
        for out,inc,t in events[q]:
            first.setdefault(out,True)
            if inc:
                first.setdefault(inc,False)
        active={p:length for p,(_,_,_,starter) in players.items() if (starter if q==1 and starter is not None else first.get(p))}
        if sorted(Counter(players[p][0] for p in active).values())!=[5,5]:
            return
        previous=length
        for out,inc,t in events[q]:
            if out not in active:
                return
            if inc:
                if inc in active or not 0<=t<=previous:
                    return
                minutes[q,out]+=active.pop(out)-t
                active[inc]=previous=t
        for p,t in active.items():
            minutes[q,p]+=t
    for p,(_,_,s,_) in players.items():
        if abs(sum(minutes[q,p] for q in events)-s)>N["sdv_redondeo_s"]:
            return
    c.executemany("insert into sdv_minutos values(?,?,?,?,?)",[(y,g,q,p,s) for (q,p),s in minutes.items() if s>0])
