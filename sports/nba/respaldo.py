"""Calendario secundario. Nunca se confunden sus resultados con actas NBA."""
from datetime import datetime, timezone
import json
from pathlib import Path
from core.datos import N, now, MX, season, require, iso

NAMES="""ATL Atlanta Hawks
BOS Boston Celtics
BKN Brooklyn Nets
CHA Charlotte Hornets
CHI Chicago Bulls
CLE Cleveland Cavaliers
DAL Dallas Mavericks
DEN Denver Nuggets
DET Detroit Pistons
GSW Golden State Warriors
HOU Houston Rockets
IND Indiana Pacers
LAC Los Angeles Clippers
LAL Los Angeles Lakers
MEM Memphis Grizzlies
MIA Miami Heat
MIL Milwaukee Bucks
MIN Minnesota Timberwolves
NOP New Orleans Pelicans
NYK New York Knicks
OKC Oklahoma City Thunder
ORL Orlando Magic
PHI Philadelphia 76ers
PHX Phoenix Suns
POR Portland Trail Blazers
SAC Sacramento Kings
SAS San Antonio Spurs
TOR Toronto Raptors
UTA Utah Jazz
WAS Washington Wizards"""
MAP={name.casefold():code for code,name in (t.split(" ",1) for t in NAMES.splitlines())}
MAP.update({"la clippers":"LAC","la lakers":"LAL","portland trailblazers":"POR"})
def fixtures(path,y):
    # Lista anual procesada en bloques, sin cargar el archivo entero.
    from core.datos import items
    result={}
    for v in items(path,None):
        val=v["DateUtc"].strip().replace(" UTC","+00:00").replace("Z","+00:00").strip()
        try:
            t=datetime.fromisoformat(val)
        except ValueError:
            t=datetime.strptime(val,"%d/%m/%Y %H:%M")
        if t.tzinfo is None:
            t=t.replace(tzinfo=timezone.utc)
        day=t.astimezone(MX).date()
        if season(day)!=y:
            continue
        a,h=(MAP.get(v[k].strip().casefold()) for k in ("AwayTeam","HomeTeam"))
        if not a or not h:
            if any("TBD" in v[k].upper() or "TBC" in v[k].upper() for k in ("HomeTeam","AwayTeam")):
                continue
            raise ValueError("Equipo sin identificar")
        key=str(day),a,h
        require(a!=h and key not in result,"Calendario alterno inconsistente")
        pv,pl=v.get("AwayTeamScore"),v.get("HomeTeamScore")
        if pv in (None,"") or pl in (None,"") or t>=now():
            pv=pl=None
        else:
            pv,pl=int(pv),int(pl)
            require(min(pv,pl)>=0,"Puntuación inválida")
        result[key]=(y,*key,t.astimezone(timezone.utc).isoformat(),pv,pl)
    require(result,"Sin registros de esta temporada")
    return list(result.values())

def secondary(f,y,live):
    c=f.con
    label=f"Fixture Download {y}–{(y+1)%100:02}"
    c.execute("""create table if not exists alterno(anio int,fecha text,visita text,local text,utc text,pv int,pl int,
                primary key(fecha,visita,local))""")
    ttl=N["vigencia_min"] if live else N["archivo_dias"]*1440
    try:
        rows=f.get(label,f"https://fixturedownload.com/feed/json/nba-{y}",lambda p:fixtures(p,y),ttl)
        require(rows,"Sin partidos")
        fresh=not f.estado.get(label,"").startswith("Vencida")
    except Exception as exc:
        f.estado.setdefault(label,"Error · "+str(exc)[:90])
        source=Path("privado")/f"nba-{y}.json"
        if not source.is_file():
            return False
        try:
            rows=fixtures(source,y)
        except Exception:
            f.estado["Archivo local "+str(y)]="Formato inválido"
            return False
        f.estado["Archivo local "+str(y)]="Copia local · solo consulta"
        fresh=False
    with c:
        c.execute("delete from alterno where anio=?",(y,))
        c.executemany("insert into alterno values(?,?,?,?,?,?,?)",rows)
    return fresh

def past(f,today):
    c=f.con
    c.execute("""create table if not exists alterno(anio int,fecha text,visita text,local text,utc text,pv int,pl int,
                primary key(fecha,visita,local))""")
    y=season(today)
    out={}
    for yr in range(y-1,y-1-N["temporadas"],-1):
        if not c.execute("select 1 from alterno where anio=? and pv is not null",(yr,)).fetchone():
            secondary(f,yr,False)
        out[str(yr)]=c.execute("select count(*) from alterno where anio=? and pv is not null and pv<>pl",(yr,)).fetchone()[0]
    return out
