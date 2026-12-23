from core.datos import N, MX, ET, now, items, require, iso, season, date, json, re, time
from collections import Counter,defaultdict
from urllib.parse import urlencode
from contextlib import contextmanager

CDN="https://cdn.nba.com/static/json/liveData/"
def seconds(value):
    m=re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",value)
    require(m,"Tiempo ilegible")
    return int(m[1] or 0)*60+float(m[2] or 0)

def box(path,gid,day=None):
    b=json.loads(path.read_bytes())["game"]
    require(b["gameId"]==gid and b["gameStatus"]==3,"Acta no final o ID incorrecto")
    utc=iso(b["gameTimeUTC"])
    d=utc.astimezone(MX).date()
    require(int(gid[3:5])==season(d)%100 and (not day or str(d)==day),"Fecha de acta distinta")
    teams=[]; scores=[]; players=[]; qs=[]
    for team in (b["awayTeam"],b["homeTeam"]):
        code=team["teamTricode"]
        teams.append(code)
        scores.append(int(team["score"]))
        periods=team["periods"]
        require([q["period"] for q in periods]==list(range(1,len(periods)+1)) and len(periods)>=4,"Periodos incompletos")
        require(sum(int(q["score"]) for q in periods)==scores[-1],"Cuartos no cuadran")
        qs.extend((gid,code,q["period"],int(q["score"]),None) for q in periods)
        pts=0
        for p in team["players"]:
            s=p.get("statistics") or {}
            pts+=int(s.get("points") or 0)
            players.append((gid,code,p["personId"],p["name"],seconds(s.get("minutes") or "PT0S"),
                s.get("points",0),s.get("reboundsTotal",0),s.get("assists",0),s.get("threePointersMade",0),int(str(p.get("starter"))=="1")))
        require(pts==scores[-1],"Puntos de jugadores no cuadran")
    require(len(b["homeTeam"]["periods"])==len(b["awayTeam"]["periods"]) and len(set(teams))==2 and scores[0]!=scores[1],"Resultado inconsistente")
    return (gid,season(d),str(d),utc.isoformat(),*teams,*scores,b.get("arena",{}).get("arenaCity",""),now().isoformat()),players,qs

def save_box(c,data):
    with c:
        c.execute("insert into partidos values(?,?,?,?,?,?,?,?,?,?)",data[0])
        c.executemany("insert into cajas values(?,?,?,?,?,?,?,?,?,?)",data[1])
        c.executemany("insert into periodos values(?,?,?,?,?)",data[2])

def plays(c,path,g):
    # Recorre solo una vez la secuencia y guarda en SQLite por partido.
    with path.open("rb") as f:
        require(re.search(rb'"gameId"\s*:\s*"'+g.encode()+rb'"',f.read(N["lectura_bytes"])),"ID de jugadas distinto")
    score=c.execute("select pv,pl,visita,local from partidos where id=?",(g,)).fetchone()
    nq=c.execute("select max(q) from periodos where id=?",(g,)).fetchone()[0]
    roster={p:(t,s,start) for p,t,s,start in c.execute("select jugador,equipo,seg,titular from cajas where id=?",(g,))}
    poss=Counter(); byq=defaultdict(list); codes={}; last=None; final=None
    with c:
        for n,a in enumerate(items(path,"actions"),1):
            q=int(a["period"]); p=a.get("personId"); team=a.get("teamId")
            kind=a.get("actionType",""); sub=a.get("subType","")
            pos=a.get("possession")
            if a.get("teamTricode") in score[2:]:
                codes[team]=a["teamTricode"]
            if pos:
                if (q,pos)!=last:
                    poss[q,pos]+=1
                last=(q,pos)
            if kind=="substitution" or (p in roster and kind in ("2pt","3pt","freethrow","rebound","turnover","jumpball","foul")):
                byq[q].append((p,seconds(a["clock"]),sub if kind=="substitution" else "seen"))
            if a.get("scoreAway") not in (None,"") and a.get("scoreHome") not in (None,""):
                final=(int(a["scoreAway"]),int(a["scoreHome"]))
            c.execute("insert into jugadas values(?,?,?,?,?,?,?,?,?,?,?,?)",(g,n,q,a.get("clock"),team,p,kind,sub,pos,a.get("description"),*(final or (None,None))))
        require(final==score[:2] and set(byq)==set(range(1,nq+1)),"Secuencia incompleta o marcador distinto")
        for (q,tid),total in poss.items():
            if tid in codes:
                c.execute("update periodos set posesiones_est=? where id=? and q=? and equipo=?",(total,g,q,codes[tid]))
        minutes=Counter(); status="Verificada"
        try:
            for q,events in byq.items():
                length=720 if q<=4 else 300
                first={}
                for p,t,k in events:
                    first.setdefault(p,k)
                active={p:length for p in roster if (roster[p][2] if q==1 else first.get(p,"in")!="in")}
                for p,t,k in events:
                    if k=="out":
                        minutes[p,q]+=active.pop(p)-t
                    elif k=="in":
                        require(p not in active,"Doble entrada")
                        active[p]=t
                for p,t in active.items():
                    minutes[p,q]+=t
                for team in score[2:]:
                    require(abs(sum(minutes[p,q] for p in roster if roster[p][0]==team)-5*length)<N["tolerancia_s"],"Quinteto incompleto")
            for p,(_,s,_) in roster.items():
                require(abs(sum(minutes[p,q] for q in byq)-s)<=N["tolerancia_s"],"Minutos no cuadran")
            require(all(p in roster and s>=0 for (p,q),s in minutes.items()),"Sustituciones ambiguas")
            c.executemany("insert into minutos values(?,?,?,?)",[(g,p,q,s) for (p,q),s in minutes.items() if s])
        except (KeyError,ValueError):
            status="Sin validar"
        c.execute("insert into detalle values(?,?,?)",(g,n,status))
    return n

def index(f,y,kind):
    params=dict(LeagueID="00",PlayerOrTeam="T",Season=f"{y}-{(y+1)%100:02}",SeasonType=kind,Counter=0,Direction="ASC",Sorter="DATE",DateFrom="",DateTo="")
    def parse(path):
        r=json.loads(path.read_bytes())["resultSets"][0]
        ids={row[r["headers"].index("GAME_ID")]:row[r["headers"].index("GAME_DATE")][:10] for row in r["rowSet"]}
        require(ids and all(x[3:5]==str(y)[-2:] for x in ids),"Índice inválido")
        return ids
    rows=f.get("NBA Stats "+kind,"https://stats.nba.com/stats/leaguegamelog?"+urlencode(params),parse,N["archivo_dias"]*1440)
    with f.con:
        f.con.executemany("replace into indices values(?,?,?,?)",[(y,kind,k,d) for k,d in rows.items()])

def pending(c,y):
    prefix=str(y)[-2:]
    known=dict(c.execute("select id,fecha from indices where anio=?",(y,)))
    for suf in ("00101","00111","00121","00131","00201","00211"):
        yield "005"+prefix+suf,None
    yield "006"+prefix+"00001",None
    listed=[k for k in known if k.startswith("002")]
    for k in listed if len(listed)==N["regular"] else ["002"+prefix+f"{i:05}" for i in range(1,N["regular"]+1)]:
        yield k,known.get(k)
    listed=[k for k in known if k.startswith("004")]
    if listed:
        for k in listed:
            yield k,known[k]
    else:
        for rnd,count in enumerate((8,4,2,1),1):
            for pair in range(count):
                wins=Counter()
                for i in range(1,8):
                    k=f"004{prefix}00{rnd}{pair}{i}"
                    yield k,None
                    row=c.execute("select case when pv>pl then visita else local end from partidos where id=?",(k,)).fetchone()
                    if row:
                        wins[row[0]]+=1
                        if wins[row[0]]==4:
                            break

def load(f,g,d):
    c=f.con
    if not c.execute("select 1 from partidos where id=?",(g,)).fetchone():
        result=f.get("Actas NBA",CDN+"boxscore/boxscore_"+g+".json",lambda p:box(p,g,d),N["archivo_dias"]*1440)
        save_box(c,result)
    if not c.execute("select 1 from detalle where id=?",(g,)).fetchone():
        f.get("Jugadas NBA",CDN+"playbyplay/playbyplay_"+g+".json",lambda p:plays(c,p,g),N["archivo_dias"]*1440)
    with c:
        c.execute("delete from errores where id=?",(g,))

@contextmanager
def single_history():
    if __import__("os").name!="nt":
        yield True
        return
    import msvcrt
    with open("datos/archivo.lock","a+b") as fp:
        fp.seek(0)
        try:
            msvcrt.locking(fp.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            yield False
        else:
            yield True

def history(f,today,full=False):
    with single_history() as free:
        if free:
            _history(f,today,full)
        else:
            f.estado["Historial"]="En proceso en otra ventana"

def _history(f,today,full=False):
    c=f.con
    y=season(today)
    years=range(y-1,y-1-N["temporadas"],-1)
    blocked=c.execute("select utc from errores where motivo like '%HTTP 403%' or motivo like '%HTTP 429%' order by utc desc limit 1").fetchone()
    if blocked and (now()-iso(blocked[0])).total_seconds()<N["plantilla_min"]*60:
        f.estado["Actas NBA"]="Pausa tras rechazo HTTP · se conserva la última copia"
        print(f.estado["Actas NBA"],flush=True)
        return
    if full:
        for yr in years:
            for kind in ("Regular Season","Playoffs"):
                try:
                    index(f,yr,kind)
                except Exception as e:
                    print(e,"· se comprobarán actas individuales",flush=True)
    def queue():
        yield from c.execute("select id,fecha from agenda where estado=3 and fecha<=? and substr(id,1,3) in ('002','004','005','006') order by fecha desc",(str(today),)).fetchall()
        for yr in years:
            yield from pending(c,yr)
    done={r[0] for r in c.execute("select id from detalle")}
    failures=total=0
    if not full:
        f.limite=time.monotonic()+N["presupuesto_s"]
    for g,d in queue():
        if g in done:
            continue
        if not full and (total>=N["lote"] or time.monotonic()>f.limite):
            break
        err=c.execute("select utc from errores where id=?",(g,)).fetchone()
        if err and (now()-iso(err[0])).total_seconds()<N["plantilla_min"]*60:
            continue
        total+=1
        try:
            load(f,g,d)
            done.add(g)
            failures=0
            if full:
                print("Acta y jugadas",g,"·",len(done),"acumulados",flush=True)
        except Exception as e:
            with c:
                c.execute("replace into errores values(?,?,?)",(g,str(e),now().isoformat()))
            print(g,e,flush=True)
            failures+=1
            if "HTTP 429" in str(e) or "HTTP 403" in str(e) or failures>=N["fallos_seguidos"]:
                break
    f.limite=None
