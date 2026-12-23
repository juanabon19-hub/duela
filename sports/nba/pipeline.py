from core.datos import db,Fuente,now,MX,season,N,require,json,Path
from sports.nba.hoy import snapshot
from sports.nba.archivo import history

def coverage(c,today):
    def count(query,*args):
        return c.execute(query,args).fetchone()[0]
    tables={name:count("select count(*) from "+name) for name in
            ("agenda","partidos","periodos","cajas","minutos","detalle","cortes","errores")}
    tables["jugadas"]=count("select coalesce(sum(acciones),0) from detalle")
    tables["plantillas"]=count("select count(distinct fuente) from cortes where fecha=? and fuente like 'Plantilla %'",str(today))
    years=[]
    for year in range(season(today)-1,season(today)-1-N["temporadas"],-1):
        def games(cond):
            return count("select count(*) from partidos where temporada=? and "+cond,year)
        regular=games("id like '002%'")
        teams=count("""select count(*) from (select team,count(*) n from
              (select local team from partidos where temporada=? and id like '002%'
               union all select visita team from partidos where temporada=? and id like '002%')
               group by team having n=?)""",year,year,N["partidos_equipo"])
        series=count("""select count(*) from (select substr(id,1,9),case when pv>pl then visita else local end,count(*) n
                    from partidos where temporada=? and id like '004%' group by 1,2 having n=4)""",year)
        total=games("1")
        plays=games("id in (select id from detalle)")
        rotations=games("id in (select id from detalle where rotacion='Verificada')")
        poss=games("id not in (select id from periodos where posesiones_est is null)")
        ok=(regular==N["regular"] and teams==N["equipos"] and series==15 and
            games("id like '005%'")==6 and games("id like '006%'")==1 and total==plays==rotations==poss)
        years.append(dict(anio=year,regular=regular,total=total,jugadas=plays,minutos=rotations,posesiones=poss,series=series,completa=ok))
    return dict(tablas=tables,temporadas=years,meta=N["regular"],
                incidencias=[list(r) for r in c.execute("select id,motivo from errores order by utc desc limit 5")])

def build():
    today=now().astimezone(MX).date()
    c=db()
    try:
        f=Fuente(c)
        data=snapshot(f,today)
        # Publicar primero la jornada. Los lotes siguientes se reanudan solos.
        if Path("datos/fase1_lista").exists():
            history(f,today)
        else:
            f.estado["Historial"]="Inicio tras confirmar la primera publicación"
        from sports.nba.sdv import pull,report
        try:
            pull(f,today)
            report(c,today,data)
            archived={t["equipo"] for g in data["partidos"] for t in g["contexto"] if t.get("archivo")}
            if archived:
                f.estado["Plantillas de respaldo"]=f"{len(archived)} equipos de archivo SDV · sin confirmar para hoy"
        except Exception as exc:
            f.estado["Archivo SDV"]="Error · "+type(exc).__name__
            print("Error SDV",exc,flush=True)
        data.update(coverage(c,today))
        if data["tablas"]["errores"] or not data["tablas"]["partidos"]:
            from sports.nba.respaldo import past
            data["alternos"]=past(f,today)
        data["lecturas"]=dict(f.last)
        if data["tablas"]["errores"]:
            f.estado["Historial"]="Parcial · consultar incidencias de actas"
        data["fuentes"]=f.estado
        data["fase"]=1
        validate(data)
        return data
    finally:
        c.close()

def validate(data):
    seen=set()
    for g in data["partidos"]:
        from core.datos import iso
        require(str(iso(g["utc"]).astimezone(MX).date())==data["fecha"],"Fecha no corresponde a CDMX")
        require(g["partido"] not in seen,"Partido duplicado")
        seen.add(g["partido"])
    require(len(json.dumps(data).encode())<=N["max_pagina_bytes"],"Exceso de datos públicos")

if __name__=="__main__":
    c=db()
    today=now().astimezone(MX).date()
    history(Fuente(c),today,True)
    print(json.dumps(coverage(c,today),indent=2))
