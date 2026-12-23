"""Referencias de prepartido. Un fallo de acceso no equivale a mercado vacío."""
import csv
import json
import math
import re
from core.datos import MX, ET, N, iso, season, require

ARCHIVO = "Calendario ESPN vía SDV"
CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/"

def numeric_id(v):
    return str(v) if re.fullmatch(r"[1-9][0-9]*",str(v)) else None

def calendar(path,today):
    from sports.nba.hoy import code, LOC
    result={}
    ambiguous=set()
    with path.open(encoding="utf-8-sig",newline="") as fp:
        rows=csv.DictReader(fp)
        require({"game_id","home_abbreviation","away_abbreviation","game_date"}<=set(rows.fieldnames or []),
                "Calendario SDV sin identificadores")
        for row in rows:
            a,h=(code(row[k+"_abbreviation"]) for k in ("away","home"))
            eid=numeric_id(row["game_id"])
            if not eid or a not in LOC or h not in LOC or a==h:
                continue
            when=row.get("game_date_time")
            if when and when not in ("NA","NaN"):
                try:
                    t=iso(when)
                except ValueError:
                    continue
                if (t if t.tzinfo else t.replace(tzinfo=ET)).astimezone(MX).date()!=today:
                    continue
            elif row["game_date"]!=str(today):
                continue
            if (a,h) in result and result[a,h]!=eid:
                ambiguous.add((a,h))
            result[a,h]=eid
    from collections import Counter
    counts=Counter(result.values())
    return {k:v for k,v in result.items() if k not in ambiguous and counts[v]==1}

def number(v):
    if isinstance(v,bool):
        return None
    try:
        x=float(v)
        return x if math.isfinite(x) else None
    except (ValueError,TypeError,OverflowError):
        return None

def draft(rows):
    for o in rows if isinstance(rows,list) else []:
        if not isinstance(o,dict):
            continue
        provider=o.get("provider")
        if not isinstance(provider,dict) or re.sub(r"\s+","",str(provider.get("name")).lower()) not in ("draftkings","draftkingssportsbook"):
            continue
        line={}
        desc=str(o.get("details") or "").strip()
        if re.fullmatch(r"(?:[A-Z]{2,4} [+-]\d+(?:\.\d+)?|PK|EVEN)",desc):
            line["details"]=desc
        spread=number(o.get("spread"))
        total=number(o.get("overUnder"))
        if spread is not None:
            line["spread"]=spread
        if total is not None and total>0:
            line["overUnder"]=total
        if line:
            return line
    return {}

def parse_core(path,url=None):
    obj=json.loads(path.read_bytes())
    rows=obj.get("items")
    require(isinstance(rows,list),"Formato de cuotas desconocido")
    require(rows or not obj.get("count"),"Respuesta incompleta")
    line=draft(rows)
    if line:
        return line
    refs=[]
    for row in rows:
        require(isinstance(row,dict),"Cuota con formato inesperado")
        if isinstance(row.get("provider"),dict) and row["provider"].get("name"):
            continue
        ref=str(row.get("$ref","")).split("?")[0].replace("http://","https://",1)
        prefix,_,pid=ref.rpartition("/")
        require(url and prefix==url and numeric_id(pid),"Proveedor sin identificar en ESPN")
        if pid not in refs:
            refs.append(pid)
    return refs or {}

def parse_detail(path):
    row=json.loads(path.read_bytes())
    require(isinstance(row.get("provider"),dict) and row["provider"].get("name"),"Proveedor sin identificar")
    return draft([row])

def core_line(f,read,eid,label):
    source="ESPN Core "+label
    url=CORE+eid+"/competitions/"+eid+"/odds"
    result=read(source,url,lambda p:parse_core(p,url))
    if not isinstance(result,list) or f.estado.get(source,"").startswith("Vencida"):
        return source,None if isinstance(result,list) else result
    # Reconstruir únicamente rutas numéricas del mismo encuentro.
    for pid in result:
        detail=source+" · "+pid
        line=read(detail,url+"/"+pid,parse_detail)
        if line is None or line or f.estado.get(detail,"").startswith("Vencida"):
            return detail,line
    return source,{}

def blocked(f,label):
    return any(err in f.estado.get(label,"") for err in ("HTTP 403","HTTP 429"))

def references(f,today,games,events,read,store,previous,clock,stale):
    from sports.nba.sdv import BASE
    archive=None
    paused=False
    current=empty=closed=failed=0
    for game in games:
        label=game["partido"]
        pair=tuple(label.split("@"))
        event=events.get(pair,{})
        key="Referencia ESPN "+label
        game.update(linea={},linea_vencida=False)
        start=iso(game["utc"])
        line={}
        source="ESPN"
        if stale:
            reason="Calendario vencido"
            failed+=1
        elif start<=clock() or game["estado"] in (2,3):
            reason="Prepartido cerrado"
            closed+=1
        elif game["estado"]!=1:
            reason="Horario sin confirmar"
            failed+=1
        else:
            good=bool(event and f.last.get(source) and not f.estado.get(source,"").startswith("Vencida"))
            if good:
                line=event.get("linea",{})
            if not line:
                eid=numeric_id(event.get("id")) if good else None
                missing=True
                reason="Sin ID de ESPN confirmado"
                if paused:
                    reason="Consulta pausada por rechazo de ESPN"
                else:
                    if not eid:
                        if archive is None:
                            url=BASE+f"schedules/nba_schedule_{season(today)+1}.csv"
                            archive=read(ARCHIVO,url,lambda p:calendar(p,today),N["plantilla_min"]) or {}
                            if f.estado.get(ARCHIVO,"").startswith("Vencida"):
                                archive={}
                        eid=archive.get(pair)
                    if eid:
                        source,line=core_line(f,read,eid,label)
                        paused=blocked(f,source)
                        if line is None or f.estado.get(source,"").startswith("Vencida") or not f.last.get(source):
                            reason="Consulta fallida · "+f.estado.get(source,"Sin respuesta")
                            line={}
                        elif not line:
                            reason="Consulta recibida sin línea verificable de DraftKings"
                            missing=False
                            empty+=1
                if not line and missing:
                    failed+=1
            if line:
                stamp=f.last[source]
                if iso(stamp)<start and clock()<start:
                    store(key,dict(linea=line,linea_utc=stamp,origen_linea=source),stamp)
                    game.update(linea=line,linea_utc=stamp,origen_linea=source,estado_linea="Prepartido")
                    current+=1
                    continue
                reason="Prepartido cerrado"
                closed+=1
        game["estado_linea"]=reason
        saved=previous(key)
        if saved and iso(saved["linea_utc"])<start:
            game.update(saved,linea_vencida=True)
    if games:
        f.estado["Líneas ESPN"]=f"{current} con línea · {empty} sin línea verificable · {failed} sin confirmar · {closed} fuera de prepartido"
