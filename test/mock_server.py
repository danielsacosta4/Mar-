import time
import json, io, math, struct, random, hashlib, sys, os
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
from PIL import Image, ImageDraw
ROOT = sys.argv[1]
random.seed(4)
COLORS = [(214,72,52),(40,90,170),(230,180,40),(30,140,110),(120,60,160),(240,120,150),(20,20,30),(200,200,190),(90,160,220),(160,90,40),(60,60,60),(250,90,40)]
artists = [("ar1","Lua Azul"),("ar2","The Northern Lights"),("ar3","Marta Fado"),("ar4","Kilo Echo"),("ar5","Sal & Pimenta")]
genres = ["Indie","Fado","Electronic","Jazz","Rock"]
albums=[]; songs=[]
names=["Maré Alta","Night Drive","Saudade","Neon Rivers","Glass Harbor","Old Tram 28","Static Bloom","Atlântico","Paper Suns","Low Tide","Kerosene","Lisboa 4AM"]
for i,n in enumerate(names):
    ar=artists[i%5]; aid=f"al{i}"
    tr=[]
    for t in range(1,9):
        sid=f"so{i}_{t}"
        s=dict(id=sid,title=f"{n.split()[0]} Song {t}" if t>1 else n,artist=ar[1],artistId=ar[0],album=n,albumId=aid,coverArt=aid,duration=40+t*7,track=t,discNumber=1,year=1975+i*4,genre=genres[i%5],isDir=False)
        if (i+t)%7==0: s["starred"]="2026-01-01T00:00:00Z"
        s.update(suffix="flac", bitRate=2300 if i%2 else 900, bitDepth=24 if i%2 else 16, samplingRate=96000 if i%2 else 44100)
        if i==5: s.update(suffix="mp3", bitRate=320, samplingRate=44100); s.pop("bitDepth")      # a lossy album
        if i==9: s.update(bitRate=4600, samplingRate=192000)                                      # 24/192
        if i not in (6,7,8,10): s["replayGain"]={"trackGain":-6.5-t*0.3,"albumGain":-7.0,"trackPeak":0.98,"albumPeak":0.99}
        s["size"]=int(s["bitRate"]*125*s["duration"]*40)
        if (i*8+t)%5==0: s["userRating"]=5
        elif (i*8+t)%7==0: s["userRating"]=4
        s["created"]=(["2024-03-02T10:00:00Z"]*7+["2024-06-11T10:00:00Z","2024-11-20T10:00:00Z","2025-02-03T10:00:00Z","2025-07-15T10:00:00Z","2026-01-09T10:00:00Z"])[i]   # a big first import, then a trickle
        s["playCount"]=(i*3+t)%9
        tr.append(s); songs.append(s)
    albums.append(dict(id=aid,name=n,artist=ar[1],artistId=ar[0],coverArt=aid,songCount=8,duration=sum(x["duration"] for x in tr),year=1975+i*4,genre=genres[i%5],playCount=random.randint(0,40),songs=tr,starred="2026-01-01T00:00:00Z" if i%4==0 else None,
        recordLabels=[{"name":"Valentim de Carvalho"}] if i%3==2 else None,releaseDate={"year":1975+i*4,"month":3,"day":14} if i%3==2 else None,
        releaseTypes=[["Album","EP","Single"][i%3]],played="2026-10-09T21:00:00Z" if i%2 else None,
        userRating={2:5,4:4,7:3}.get(i)))
# 1.9.2 smart playlists: when each album was added (Navidrome's album "created"; two in the last 30 days, one just
# outside), two albums never played (al6 at 0, al8 with no playCount at all, as Navidrome leaves it out), and when each
# played song was last played (some over six months ago, the rest in the last few weeks).
_now=time.time(); _iso=lambda t: time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(t))
for i,a in enumerate(albums):
    a['created']={11:_iso(_now-3*86400),10:_iso(_now-12*86400),9:_iso(_now-45*86400)}.get(i,a['songs'][0]['created'])
    for t,x in enumerate(a['songs'],1):
        if x['playCount']: x['played']="2025-01-15T20:00:00Z" if (i+t)%3==0 else _iso(_now-((i+t)%20+1)*86400)
albums[6]['playCount']=0; albums[6].pop('played',None); albums[8]['playCount']=None
# Credits on one album, as Navidrome reports them (OpenSubsonic "contributors").
for s in albums[2]['songs']:
    s['contributors']=[{"role":"composer","artist":{"id":"c1","name":"Amália Rodrigues"}},{"role":"performer","subRole":"portuguese guitar","artist":{"id":"c2","name":"Rui Lourenço"}},{"role":"producer","artist":{"id":"c3","name":"Pedro Lima"}}]
def strip(a): return {k:v for k,v in a.items() if k!="songs" and v is not None}
def ok(**kw): return {"subsonic-response":{"status":"ok","version":"1.16.1","openSubsonic":True,**kw}}
def tone(sec=8):
    sr=8000; n=sr*sec; buf=io.BytesIO()
    data=b''.join(struct.pack('<h',int(3000*math.sin(2*math.pi*440*i/sr))) for i in range(n))
    buf.write(b'RIFF'+struct.pack('<I',36+len(data))+b'WAVEfmt '+struct.pack('<IHHIIHH',16,1,1,sr,sr*2,2,16)+b'data'+struct.pack('<I',len(data))+data)
    return buf.getvalue()
WAV=tone()
LONG={}   # /__real?1: songs as long as their tag says (test_mobile), built once per length
log=[]
class H(SimpleHTTPRequestHandler):
    def __init__(s,*a,**k): super().__init__(*a,directory=ROOT,**k)
    def log_message(s,*a): pass
    def send_json(s,obj):
        b=json.dumps(obj).encode(); s.send_response(200); s.send_header('Content-Type','application/json'); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_GET(s):
        u=urlparse(s.path)
        if u.path.startswith('/lb/1/'): return s.lb(u)
        if u.path.startswith('/mb/'): return s.mb(u)
        if not u.path.startswith('/rest/'): return super().do_GET()
        m=u.path[6:].replace('.view',''); q={k:v[0] for k,v in parse_qs(u.query).items()}
        if STATE.get('down'): s.close_connection=True; s.connection.shutdown(2); return   # server unreachable (whole API)
        log.append(m)
        tok=hashlib.md5(('secret'+q.get('s','')).encode()).hexdigest()
        if q.get('u')!='demo' or q.get('t')!=tok:
            return s.send_json({"subsonic-response":{"status":"failed","error":{"code":40,"message":"Wrong username or password"}}})
        if m=='ping': return s.send_json(ok())
        if m=='getCoverArt':
            idx=int(''.join(c for c in q['id'] if c.isdigit()) or 0)%len(COLORS); sz=int(q.get('size',300))
            im=Image.new('RGB',(sz,sz),COLORS[idx]); d=ImageDraw.Draw(im); d.ellipse((sz*.2,sz*.2,sz*.8,sz*.8),fill=tuple(255-c for c in COLORS[idx]))
            b=io.BytesIO(); im.save(b,'JPEG'); b=b.getvalue()
            s.send_response(200); s.send_header('Content-Type','image/jpeg'); s.send_header('Content-Length',str(len(b))); s.end_headers(); return s.wfile.write(b)
        if m=='stream':
            log.append('stream '+q['id']+' '+q.get('format','orig')+(' est' if q.get('estimateContentLength')=='true' else ''))
            if STATE.get('down'): s.close_connection=True; s.connection.shutdown(2); return   # network failure (test_round8)
            if STATE.get('navi'): return navi_stream(s,q)
            if STATE.get('hires') and q.get('format')=='raw': return hires_stream(s,q)
            if r14_wants(q): return r14_stream(s,q)
            rng=s.headers.get('Range'); data=WAV
            if STATE.get('real'):
                d=next((x['duration'] for x in songs if x['id']==q['id']),8)-int(q.get('timeOffset') or 0)
                data=LONG.setdefault(d,tone(max(1,d)))
            # Plain mode keeps every stream simple (a WAV with its size and byte ranges): these suites test Maré's own logic.
            # How converted streams really arrive is covered by /__navi (imitation) and test_navidrome (the real server).
            if rng:
                a,b=rng.replace('bytes=','').split('-'); a=int(a or 0); b=int(b) if b else len(data)-1
                s.send_response(206); s.send_header('Content-Range',f'bytes {a}-{b}/{len(data)}'); data=data[a:b+1]
            else: s.send_response(200)
            s.send_header('Accept-Ranges','bytes'); s.send_header('Content-Type','audio/wav'); s.send_header('Content-Length',str(len(data))); s.end_headers(); return s.wfile.write(data)
        if m=='getAlbumList2':
            t=q['type']; L=albums[:]
            if t=='random': random.shuffle(L)
            elif t=='alphabeticalByName': L.sort(key=lambda a:a['name'])
            elif t=='frequent': L.sort(key=lambda a:-(a.get('playCount') or 0))
            elif t=='newest': L.sort(key=lambda a:a['created'],reverse=True)
            elif t=='highest': L.sort(key=lambda a:-(a.get('userRating') or 0))
            elif t=='recent': L=L[3:9]
            elif t=='starred': L=[a for a in L if a.get('starred')]
            elif t=='byGenre': L=[a for a in L if a['genre']==q.get('genre')]
            elif t=='byYear': L=[a for a in L if int(q['fromYear'])<=a['year']<=int(q['toYear'])]
            off=int(q.get('offset',0)); size=int(q.get('size',10))
            return s.send_json(ok(albumList2={"album":[strip(a) for a in L[off:off+size]]}))
        if m=='getAlbum':
            a=next(a for a in albums if a['id']==q['id']); d=strip(a); d['song']=a['songs']; return s.send_json(ok(album=d))
        if m=='getAlbumInfo2':
            if q['id']=='al2': return s.send_json(ok(albumInfo={"notes":"Recorded over four nights in a small Alfama tavern, with the windows open to the street. <a href='https://www.last.fm/music/x'>Read more on Last.fm</a>"}))
            return s.send_json(ok(albumInfo={}))
        if m=='getArtists':
            return s.send_json(ok(artists={"index":[{"name":n[1][0],"artist":[{"id":n[0],"name":n[1],"coverArt":"ar-"+n[0][-1],"albumCount":3}]} for n in artists]}))
        if m=='getArtist':
            ar=next(x for x in artists if x[0]==q['id'])
            return s.send_json(ok(artist={"id":ar[0],"name":ar[1],"coverArt":"ar-"+ar[0][-1],"album":[strip(a) for a in albums if a['artistId']==ar[0]]}))
        if m=='getArtistInfo2':
            return s.send_json(ok(artistInfo2={"biography":"A <b>test</b> biography for this artist. <a href='x'>Read more</a>","similarArtist":[{"id":x[0],"name":x[1],"coverArt":"ar-"+x[0][-1]} for x in artists if x[0]!=q['id']][:3]}))
        if m=='getTopSongs':
            return s.send_json(ok(topSongs={"song":[x for x in songs if x['artist']==q['artist']][:5]}))
        if m=='getGenres':
            return s.send_json(ok(genres={"genre":[{"value":g,"songCount":10,"albumCount":3} for g in genres]}))
        if m=='getRandomSongs':
            L=songs[:]; random.shuffle(L); return s.send_json(ok(randomSongs={"song":L[:int(q.get('size',10))]}))
        if m=='getStarred2':
            return s.send_json(ok(starred2={"song":[x for x in songs if x.get('starred')],"album":[strip(a) for a in albums if a.get('starred')],"artist":[]}))
        if m=='search3':
            qq=q.get('query','').lower(); off=int(q.get('songOffset',0)); sc=int(q.get('songCount',20))
            so=[x for x in songs if qq in x['title'].lower() or qq in x['artist'].lower()]
            return s.send_json(ok(searchResult3={"artist":[{"id":a[0],"name":a[1],"coverArt":"ar-"+a[0][-1]} for a in artists if qq and qq in a[1].lower()],
              "album":[strip(a) for a in albums if qq and qq in a['name'].lower()],"song":so[off:off+sc]}))
        if m=='getPlaylists':
            return s.send_json(ok(playlists={"playlist":[{k:v for k,v in p.items() if k!='ids'}|{"songCount":len(p['ids'])} for p in PL.values()]}))
        if m=='getPlaylist':
            p=PL[q['id']]; return s.send_json(ok(playlist={k:v for k,v in p.items() if k!='ids'}|{"songCount":len(p['ids']),"entry":[SID[i] for i in p['ids']]}))
        if m=='createPlaylist':
            ids=parse_qs(u.query).get('songId',[])
            if 'playlistId' in q: PL[q['playlistId']]['ids']=ids; pid=q['playlistId']
            else:
                pid='pl%d'%(len(PL)+10); PL[pid]={"id":pid,"name":q['name'],"owner":"demo","coverArt":"pl-9","duration":0,"ids":ids}
            p=PL[pid]; return s.send_json(ok(playlist={k:v for k,v in p.items() if k!='ids'}|{"entry":[SID[i] for i in p['ids']]}))
        if m=='updatePlaylist':
            p=PL[q['playlistId']]; qq=parse_qs(u.query)
            if 'name' in q: p['name']=q['name']
            for i in sorted(map(int,qq.get('songIndexToRemove',[])),reverse=True): p['ids'].pop(i)
            p['ids']+=qq.get('songIdToAdd',[]); return s.send_json(ok())
        if m=='deletePlaylist':
            PL.pop(q['id'],None); return s.send_json(ok())
        if m=='getSimilarSongs2':
            L=[x for x in songs if x['id']!=q['id']]; random.shuffle(L); return s.send_json(ok(similarSongs2={"song":L[:int(q.get('count',20))]}))
        if m=='getSong':
            return s.send_json(ok(song=next(x for x in songs if x['id']==q['id'])))
        if m=='getLyricsBySongId':
            if q['id'].endswith('_2'):
                return s.send_json(ok(lyricsList={"structuredLyrics":[{"lang":"eng","synced":True,"offset":0,"line":[{"start":i*2500,"value":f"Synced line number {i+1} of this song"} for i in range(24)]}]}))
            return s.send_json(ok(lyricsList={"structuredLyrics":[]}))
        if m=='getLyrics':
            return s.send_json(ok(lyrics={}))
        if m=='startScan':
            SCAN['until']=time.time()+3; SCAN['n']+=1; log.append('startScan')
            return s.send_json(ok(scanStatus={"scanning":True,"count":len(songs)+SCAN['n']*2-2}))
        if m=='getScanStatus':
            busy=time.time()<SCAN['until']; k=SCAN['n']-(1 if busy else 0)
            return s.send_json(ok(scanStatus={"scanning":busy,"count":len(songs)+k*2,"lastScan":"2026-10-10T10:00:00Z" if not k else f"2026-10-13T10:00:0{k%10}Z"}))
        if m=='setRating':
            log.append('setRating '+q['id']+' '+q['rating']); n=int(q['rating'])
            for x in songs+albums:
                if x['id']==q['id']:
                    if n: x['userRating']=n
                    else: x.pop('userRating',None)
            return s.send_json(ok())
        if m in ('scrobble','star','unstar'):
            return s.send_json(ok())
        return s.send_json({"subsonic-response":{"status":"failed","error":{"code":0,"message":"unknown "+m}}})
SID={x['id']:x for x in songs}
PL={"pl1":{"id":"pl1","name":"Road Trip","owner":"demo","coverArt":"pl-1","duration":600,"ids":[x['id'] for x in songs[5:15]]},
    "pl2":{"id":"pl2","name":"Shared Mix","owner":"someone","readonly":True,"coverArt":"pl-2","duration":400,"ids":[x['id'] for x in songs[20:26]]}}
def lbtrack(t,a,mb='x'):
    return {"title":t,"creator":a,"album":"Some Album","identifier":["https://musicbrainz.org/recording/"+mb],
            "extension":{"https://musicbrainz.org/doc/jspf#track":{"additional_metadata":{"caa_id":1,"caa_release_mbid":"r"}}}}
def lb(s,u):
    p=u.path[6:]; log.append('LB '+p)
    if p=='validate-token':
        tok=s.headers.get('Authorization','')
        return s.send_json({"code":200,"valid":tok=='Token good',"user_name":"modren12" if tok=='Token good' else None,"message":"x"})
    if p.endswith('/playlists/createdfor'):
        def pl(mb,title,date,patch): return {"playlist":{"identifier":"https://listenbrainz.org/playlist/"+mb,"title":title,"date":date,
            "extension":{"https://musicbrainz.org/doc/jspf#playlist":{"additional_metadata":{"algorithm_metadata":{"source_patch":patch}}}}}}
        return s.send_json({"playlists":[pl("wj2","Weekly Jams for modren12, week of 2026-10-06 Mon","2026-10-06T00:00:00","weekly-jams"),
            pl("wj1","Weekly Jams for modren12, week of 2026-09-29 Mon","2026-09-29T00:00:00","weekly-jams"),
            pl("we1","Weekly Exploration for modren12, week of 2026-10-06 Mon","2026-10-06T00:00:01","weekly-exploration"),
            pl("dj1","Daily Jams for modren12, 2026-10-12 Mon","2026-10-12T00:00:00","daily-jams")],"count":4})
    if p.startswith('playlist/'):
        tr=[lbtrack(x['title'],x['artist'],x['id']) for x in songs[::5][:12]]+[lbtrack("Song Not Owned %d"%i,"Unknown Band %d"%i) for i in range(5)]
        return s.send_json({"playlist":{"title":"Weekly Jams for modren12, week of 2026-10-06 Mon","annotation":"<p>Songs you love, plus a few <b>new</b> ones.</p>","track":tr}})
    if p.endswith('/artists'):
        return s.send_json({"payload":{"total_artist_count":9,"artists":[{"artist_name":a[1],"listen_count":10} for a in artists]+[{"artist_name":"Not Here","listen_count":3}]}})
    if p.endswith('/releases'):
        return s.send_json({"payload":{"from_ts":1791763200,"to_ts":1792368000,"total_release_count":14,"releases":[
            {"release_name":"Not In Library","artist_name":"Somebody","listen_count":30},
            {"release_name":"Saudade (Remastered)","artist_name":"Marta Fado","listen_count":23},
            {"release_name":"Neon Rivers","artist_name":"Kilo Echo","listen_count":8}]}})
    if p.endswith('/listening-activity'):
        return s.send_json({"payload":{"from_ts":1791763200,"to_ts":1792368000,"listening_activity":
            [{"from_ts":1791158400+d*86400,"listen_count":5} for d in range(7)]+[{"from_ts":1791763200+d*86400,"listen_count":30+d} for d in range(7)]}})
    if p.endswith('/recordings'):
        return s.send_json({"payload":{"recordings":[{"track_name":x['title'],"artist_name":x['artist'],"listen_count":5} for x in songs[1::7][:12]]}})
    if p=='explore/lb-radio':
        if s.headers.get('Authorization')!='Token good': s.send_response(401); s.end_headers(); return
        tr=[lbtrack(x['title'],x['artist']) for x in songs[2::3][:20]]
        return s.send_json({"payload":{"jspf":{"playlist":{"track":tr}},"feedback":[]}})
    s.send_response(404); s.end_headers()
H.lb=lb
# Listening history for the time machine: 2024-01-01 .. yesterday, a few plays a day (Sal & Pimenta only from 2025).
import datetime as _dt
SCAN={'until':0,'n':0}
LISTENS=[]
# The last 7 days (today and the six before) hold a fixed set instead (RECENT below, for Recently Played / test_round16).
_now=_dt.datetime.now(); _mid=_now.replace(hour=0,minute=0,second=0,microsecond=0)
_r=random.Random(7); _d=_dt.datetime(2024,1,1,12); _end=_mid-_dt.timedelta(days=6)
while _d<_end:
    for k in range(_r.randint(0,5)):
        x=_r.choice(songs[:40]+songs[:16])
        if x['artist']=='Sal & Pimenta' and _d.year<2025: continue
        LISTENS.append({"listened_at":int((_d+_dt.timedelta(minutes=17*k)).timestamp()),"track_metadata":{"artist_name":x['artist'],"track_name":x['title'],"release_name":x['album'],"additional_info":{"duration_ms":x['duration']*1000*4}}})
    if _d.month==10 and _d.day==13 and _d.year==2025:
        for k in range(6): x=albums[2]['songs'][k]; LISTENS.append({"listened_at":int((_d+_dt.timedelta(hours=2,minutes=5*k)).timestamp()),"track_metadata":{"artist_name":x['artist'],"track_name":x['title'],"release_name":x['album']}})
    _d+=_dt.timedelta(days=1)
_d=_dt.datetime.now().replace(hour=20,minute=0,second=0,microsecond=0)-_dt.timedelta(days=90)
while _d<_end:      # evenings: a different crowd from the noon listens
    for k in range(3):
        x=songs[16+(_d.toordinal()*3+k*7)%24]
        LISTENS.append({"listened_at":int((_d+_dt.timedelta(minutes=9*k)).timestamp()),"track_metadata":{"artist_name":x['artist'],"track_name":x['title'],"release_name":x['album']}})
    _d+=_dt.timedelta(days=1)
# Recently Played (#/recent): newest first. None = a song that isn't in the library. Today's plays are spread between
# midnight and now; the other days at fixed times. Song ids are so<album>_<track>.
SID0={x['id']:x for x in songs}
RECENT=[(0,.9,'so1_3'),(0,.8,'so1_3'),(0,.7,'so1_3'),(0,.6,None),(0,.5,'so2_1'),(0,.4,'so4_2'),
        (1,(21,40),'so3_4'),(1,(21,30),'so5_1'),(1,(21,20),None),(1,(21,10),'so6_2'),
        (3,(20,15),'so7_1'),(3,(20,5),'so8_5'),(5,(9,30),'so9_2'),(5,(9,20),'so0_1')]
for _back,_t,_id in RECENT:
    _at=_mid+(_now-_mid)*_t if _back==0 else _mid-_dt.timedelta(days=_back)+_dt.timedelta(hours=_t[0],minutes=_t[1])
    x=SID0.get(_id) or {'artist':'Nobody Here','title':'Phantom Signal %d'%_back,'album':'Not In The Library'}
    LISTENS.append({"listened_at":int(_at.timestamp()),"track_metadata":{"artist_name":x['artist'],"track_name":x['title'],"release_name":x['album']}})
LISTENS.sort(key=lambda l:-l['listened_at'])
_lb=lb
def lb2(s,u):
    p=u.path[6:]; q={k:v[0] for k,v in parse_qs(u.query).items()}
    if p.endswith('/listens'):
        mx=int(q.get('max_ts','9999999999')); n=int(q.get('count','25'))
        page=[l for l in LISTENS if l['listened_at']<mx][:n]; log.append('LB listens '+str(mx))
        return s.send_json({"payload":{"count":len(page),"listens":page}})
    if p.endswith('/listening-activity') and q.get('range')=='all_time':
        ys={}
        for l in LISTENS: y=_dt.datetime.fromtimestamp(l['listened_at']).year; ys[y]=ys.get(y,0)+1
        return s.send_json({"payload":{"range":"all_time","listening_activity":[{"time_range":str(y),"listen_count":c,"from_ts":0,"to_ts":0} for y,c in sorted(ys.items())]}})
    if p.endswith('/fresh_releases'):
        today=_dt.date.today()
        def rel(name,artist,days,typ='Album',rg=None,sec=None): return {"release_name":name,"artist_credit_name":artist,"release_date":str(today+_dt.timedelta(days=days)),
            "release_group_mbid":rg or ('rg-'+name.lower().replace(' ','-')),"release_mbid":'rel-'+name.lower().replace(' ','-'),"release_group_primary_type":typ,
            "release_group_secondary_type":sec,"caa_id":None,"caa_release_mbid":None,"confidence":1}
        return s.send_json({"payload":{"releases":[rel("Saudade","Marta Fado",-5),rel("Fado Novo","Marta Fado",-12),rel("Glass Harbor II","Sal & Pimenta",-30,"EP"),
            rel("Lua Cheia","Lua Azul",21),rel("Northern Nights","The Northern Lights",-60),
            rel("Radio Edit","Marta Fado",-3,"Single"),rel("Ao Vivo no Coliseu","Marta Fado",-8,"Album",sec="Live")],"user_id":"modren12"}})
    return _lb(s,u)
H.lb=lb2
def mb(s,u):
    p=u.path[4:]; q={k:v[0] for k,v in parse_qs(u.query).items()}; log.append('MB '+p+' '+u.query)
    if STATE.get('mbbusy'): s.send_response(503); s.end_headers(); return
    if p=='artist':
        name=q['query'].split('"')[1]
        # Countries the way MusicBrainz gives them: most artists carry one; ar4 is a person filed under a city (the
        # country is found by walking up its areas); ar5 isn't on MusicBrainz at all; ar2 has a namesake elsewhere.
        # Towns (1.8.4): ar1 has one, ar3 only a region, ar2 only its country, ar4 a city (and no country: see above).
        geo={"ar1":{"country":"PT","area":{"id":"area-pt","name":"Portugal","type":"Country"},"begin-area":{"id":"area-lx","name":"Lisboa","type":"City"}},
             "ar2":{"country":"NO","area":{"id":"area-no","name":"Norway","type":"Country"},"begin-area":{"id":"area-no","name":"Norway","type":"Country"}},
             "ar3":{"country":"PT","begin-area":{"id":"area-alg","name":"Algarve","type":"Subdivision"}},
             "ar4":{"begin-area":{"id":"area-city","name":"Chicago","type":"City"}}}
        out=[{"id":"mb-"+a[0],"name":a[1],"score":100,**geo.get(a[0],{})} for a in artists if a[1]==name and a[0]!="ar5"]
        if name=="The Northern Lights": out.append({"id":"mb-other","name":"The Northern Lights","score":72,"country":"GB"})
        if not out: out=[{"id":"mb-wrong","name":name+" Tribute Band","score":100,"country":"DE"}]   # the top hit always scores 100
        return s.send_json({"artists":out})
    if p=='area/area-city': return s.send_json({"id":"area-city","name":"Chicago","relations":[{"type":"part of","direction":"forward","area":{"id":"area-district","name":"Austin"}},{"type":"part of","direction":"backward","area":{"id":"area-county","name":"Cook County"}}]})
    if p=='area/area-county': return s.send_json({"id":"area-county","name":"Cook County","relations":[{"type":"part of","direction":"backward","area":{"id":"area-state","name":"Illinois","iso-3166-2-codes":["US-IL"]}}]})
    if p=='release-group':
        aid=q['artist'][3:]; own=[a for a in albums if a['artistId']==aid]
        rgs=[{"id":"rg-"+a['id'],"title":a['name']+(" (Deluxe Edition)" if i==0 else ""),"primary-type":"Album","secondary-types":[],"first-release-date":str(a['year'])} for i,a in enumerate(own)]
        rgs+=[{"id":"rg-miss1-"+aid,"title":"Fado Novo" if aid=='ar3' else "Lost Tapes","primary-type":"Album","secondary-types":[],"first-release-date":"2001-05-04"},
              {"id":"rg-miss2-"+aid,"title":"Small Hours","primary-type":"EP","secondary-types":[],"first-release-date":"2015"},
              {"id":"rg-live-"+aid,"title":"Live at the Coliseu","primary-type":"Album","secondary-types":["Live"],"first-release-date":"2010"},
              {"id":"rg-future-"+aid,"title":"Next Year","primary-type":"Album","secondary-types":[],"first-release-date":"2099-01-01"}]
        return s.send_json({"release-group-count":len(rgs),"release-groups":rgs})
    s.send_response(404); s.end_headers()
H.mb=mb
# Ratings sync: ListenBrainz lookup + feedback, MusicBrainz OAuth + rating. Everything sent is kept for the tests (/__sent).
SENT=[]; STATE={}
_lb3=H.lb
def lb3(s,u):
    if u.path.endswith('/metadata/lookup/'):
        q={k:v[0] for k,v in parse_qs(u.query).items()}
        if 'Missing' in q.get('recording_name',''): return s.send_json({})
        return s.send_json({"recording_mbid":"rec-"+q.get('recording_name','').lower().replace(' ','-'),"artist_credit_name":q.get('artist_name')})
    return _lb3(s,u)
H.lb=lb3
_get=H.do_GET
def do_GET(s):
    u=urlparse(s.path)
    if u.path=='/__sent': return s.send_json(SENT)
    if u.path=='/__down': STATE['down']=u.query=='1'; return s.send_json(STATE)
    if u.path=='/__real': STATE['real']=u.query=='1'; return s.send_json(STATE)
    # 1.9.0: /geo.json is what the container's mare-geo job writes. /__geo?<file> serves that file there, /__geo? none (404,
    # like a server where the lookups aren't set up). /__mbbusy?1 makes "MusicBrainz" answer 503 to everything.
    if u.path=='/__geo': STATE['geo']=unquote(u.query); return s.send_json(STATE)
    if u.path=='/__mbbusy': STATE['mbbusy']=u.query=='1'; return s.send_json(STATE)
    if u.path=='/geo.json':
        f=STATE.get('geo')
        if not f or not os.path.exists(f): s.send_response(404); s.end_headers(); return
        data=open(f,'rb').read(); s.send_response(200); s.send_header('Content-Type','application/json'); s.send_header('Cache-Control','no-cache'); s.send_header('Content-Length',str(len(data))); s.end_headers(); return s.wfile.write(data)
    if u.path=='/__hires': STATE['hires']=u.query=='1'; return s.send_json({**STATE,'kinds':HIRES})
    if u.path=='/__log': return s.send_json(log)
    if u.path=='/mbo/userinfo': return s.send_json({"sub":"modren12mb"})
    return _get(s)
H.do_GET=do_GET
def do_POST(s):
    u=urlparse(s.path); body=s.rfile.read(int(s.headers.get('Content-Length') or 0)).decode()
    SENT.append({"path":u.path,"query":u.query,"auth":s.headers.get('Authorization',''),"body":body})
    if u.path=='/mbo/token': return s.send_json({"access_token":"mbtok","refresh_token":"mbref","expires_in":3600,"token_type":"Bearer"})
    if u.path in ('/lb/1/feedback/recording-feedback','/mb/rating'): return s.send_json({"status":"ok"})
    s.send_response(404); s.end_headers()
H.do_POST=do_POST
# /__navi?1: streams behave like the real Navidrome (test_streams). Originals are real FLAC files with byte ranges;
# converted ones come from the same ffmpeg command Navidrome runs, sent as they are produced, with no size and no ranges.
# With estimateContentLength the size Navidrome announces is duration x kbps x 128 bytes, which is rarely the real size:
# Go then cuts the response at that size, or closes it early when the real stream is shorter.
import subprocess, tempfile
SRC={}
def source(d):
    if d not in SRC:
        f=os.path.join(tempfile.gettempdir(),f'mare-src-{d}.flac')
        if not os.path.exists(f):
            subprocess.run(['ffmpeg','-v','0','-y','-f','lavfi','-i',f'sine=f=330:d={d}','-f','lavfi','-i',f'anoisesrc=d={d}:c=pink:a=0.25',
                '-filter_complex','amix=inputs=2:duration=first','-ac','2','-ar','44100','-c:a','flac',f],check=True)
        SRC[d]=f
    return SRC[d]
# /__hires?1 (test_round11): original files are real FLACs of a known kind, so the hi-res check can be checked.
# By album: al1 a true 24/96 recording, al3 CD sound stretched to 96 kHz, al7 16-bit sound padded to 24-bit,
# al9 a 96 kHz recording stretched to 192 kHz, al11 true 24/96 again.
HIRES={'al1':'native','al3':'upsampled','al7':'padded','al9':'upsampled','al11':'native'}
def hires_file(kind,aid):
    d=tempfile.gettempdir(); f=os.path.join(d,f'mare-hires-{aid}.flac')
    if not os.path.exists(f):
        ff=['ffmpeg','-v','0','-y']; fl=['-c:a','flac','-sample_fmt','s32','-bits_per_raw_sample','24']
        noise=lambda rate: ['-f','lavfi','-i',f'anoisesrc=d=14:c=pink:r={rate}:a=0.2']
        if kind=='native': subprocess.run(ff+noise(96000)+fl+[f],check=True)
        else:
            w=os.path.join(d,f'mare-hires-{aid}.wav')
            if aid=='al9':      # 96 kHz -> 192 kHz
                subprocess.run(ff+noise(96000)+['-c:a','pcm_s24le',w],check=True)
                subprocess.run(ff+['-i',w,'-af','aresample=192000:filter_size=512:cutoff=0.98']+fl+[f],check=True)
            elif kind=='upsampled':   # CD -> 96 kHz
                subprocess.run(ff+noise(44100)+['-c:a','pcm_s16le',w],check=True)
                subprocess.run(ff+['-i',w,'-af','aresample=96000:filter_size=512:cutoff=0.98,aresample=osf=s32']+fl+[f],check=True)
            else:               # 16-bit at 96 kHz, saved as 24-bit
                subprocess.run(ff+noise(96000)+['-c:a','pcm_s16le',w],check=True)
                subprocess.run(ff+['-i',w]+fl+[f],check=True)
    return f
def hires_stream(s,q):
    aid=next((x['albumId'] for x in songs if x['id']==q['id']),'')
    data=open(hires_file(HIRES.get(aid,'native'),aid),'rb').read(); rng=s.headers.get('Range')
    if rng:
        a,b=rng.replace('bytes=','').split('-'); a=int(a or 0); b=min(int(b),len(data)-1) if b else len(data)-1
        s.send_response(206); s.send_header('Content-Range',f'bytes {a}-{b}/{len(data)}'); data=data[a:b+1]
    else: s.send_response(200)
    s.send_header('Accept-Ranges','bytes'); s.send_header('Content-Type','audio/flac'); s.send_header('Content-Length',str(len(data))); s.end_headers(); return s.wfile.write(data)
def navi_stream(s,q):
    d=next((x['duration'] for x in songs if x['id']==q['id']),8); src=source(d); fmt=q.get('format')
    if not fmt or fmt=='raw':
        data=open(src,'rb').read(); rng=s.headers.get('Range')
        if rng:
            a,b=rng.replace('bytes=','').split('-'); a=int(a or 0); b=min(int(b),len(data)-1) if b else len(data)-1
            s.send_response(206); s.send_header('Content-Range',f'bytes {a}-{b}/{len(data)}'); data=data[a:b+1]
        else: s.send_response(200)
        s.send_header('Accept-Ranges','bytes'); s.send_header('Content-Type','audio/flac'); s.send_header('Content-Length',str(len(data))); s.end_headers(); return s.wfile.write(data)
    kbps=int(q.get('maxBitRate') or 128); off=int(q.get('timeOffset') or 0)
    cmd=['ffmpeg','-v','0','-i',src,'-ss',str(off),'-map','0:a:0','-b:a',f'{kbps}k']+(['-c:a','libopus','-f','opus'] if fmt=='opus' else ['-f','mp3'])+['-']
    # HTTP/1.1 like Navidrome behind Caddy: chunked when there is no size; with a size, the bytes simply stop where they stop.
    s.protocol_version='HTTP/1.1'
    s.send_response(200); s.send_header('Accept-Ranges','none'); s.send_header('Content-Type','audio/ogg' if fmt=='opus' else 'audio/mpeg')
    limit=None
    if q.get('estimateContentLength')=='true': limit=int(d*kbps/8*1024); s.send_header('Content-Length',str(limit))
    else: s.send_header('Transfer-Encoding','chunked')
    s.send_header('X-Content-Duration',str(d)); s.send_header('Connection','close'); s.end_headers(); s.close_connection=True
    pr=subprocess.Popen(cmd,stdout=subprocess.PIPE); sent=0; total=0
    try:
        while True:
            b=pr.stdout.read(16384)
            if not b: break
            total+=len(b)
            if limit is not None: b=b[:max(0,limit-sent)]
            if b:
                s.wfile.write(b if limit is not None else b'%x\r\n'%len(b)+b+b'\r\n'); sent+=len(b)
        if limit is None: s.wfile.write(b'0\r\n\r\n')
    except Exception: pass
    finally: pr.kill()
    log.append(f"navi {q['id']} {fmt} {kbps} from {off}: real size {total}, announced {limit}, sent {sent}")
_get2=H.do_GET
def do_GET2(s):
    u=urlparse(s.path)
    if u.path=='/__navi': STATE['navi']=u.query=='1'; return s.send_json(STATE)
    # The container's updater status (update.json). /__update?<state>[&<installed version>] sets it, /__update? removes it.
    if u.path=='/__update':
        st,_,ver=u.query.partition('&')
        STATE['update']={"checked":time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),"installed":ver or open(os.path.join(ROOT,'app.js')).read().split("MARE_VERSION = '")[1].split("'")[0],"state":st,"note":"Could not reach GitHub" if st=='offline' else ""} if st else None
        return s.send_json(STATE['update'] or {})
    if u.path=='/update.json':
        if STATE.get('update'): return s.send_json(STATE['update'])
        s.send_response(404); s.end_headers(); return
    return _get2(s)
H.do_GET=do_GET2
# test_round14 (phone playback edge cases). Converted streams = requests with a format (what saved-ahead copies fetch):
# /__conv?<mode>[&<id>,<id>] applies <mode> to those songs (all songs when no ids): cut = a complete, valid file of half
# the song (the converter stopped early, HTTP says all is well), hang = headers then nothing until the mode is cleared,
# slow<N> = answer after N seconds, fail = HTTP 500. /__conv? clears it.
# /__trickle?1: originals (no format) arrive at 1.25x the playing speed (/__trickle?<bytes per s> to choose), so they are never fully loaded early on; such a
# stream is cut at the network level as soon as /__down?1 or /__livefail?1 is set. /__livefail?1 also refuses new
# original streams (the API keeps answering). /__hangapi?1: every other /rest/ call (ping…) waits until it is cleared.
# /__hold?<id>: a stream that sends its header and the first 3 s, then nothing until /__hold? (a stuck answer).
# /__swver?<v>: sw.js is served with VERSION = <v> (a new release's service worker). /__swver? = the real file.
def r14_wants(q):
    c=STATE.get('conv')
    if q.get('format') and q.get('format')!='raw' and c and (not c[1] or q['id'] in c[1]): return True
    if not q.get('format') and (STATE.get('trickle') or STATE.get('livefail')): return True
    return False
def r14_wav(q, part=1.0):
    d=next((x['duration'] for x in songs if x['id']==q['id']),8)-int(q.get('timeOffset') or 0)
    return tone(max(1,int(d*part)))
def r14_stream(s,q):
    c=STATE.get('conv')
    if q.get('format') and q.get('format')!='raw':
        mode=c[0]; log.append(f"conv {mode} {q['id']}")
        if mode=='fail': s.send_response(500); s.send_header('Content-Length','0'); s.end_headers(); return
        if mode=='hang':
            data=r14_wav(q); s.send_response(200); s.send_header('Content-Type','audio/wav'); s.send_header('Content-Length',str(len(data))); s.end_headers()
            try:
                s.wfile.write(data[:44]); s.wfile.flush()
                while (STATE.get('conv') or ('',))[0]=='hang': time.sleep(0.2)
                s.wfile.write(data[44:]); log.append(f"conv hang {q['id']} released")
            except Exception: pass
            return
        if mode.startswith('slow'): time.sleep(float(mode[4:] or 5))
        data=r14_wav(q, 0.5 if mode=='cut' else 1.0)
        s.send_response(200); s.send_header('Content-Type','audio/wav'); s.send_header('Content-Length',str(len(data))); s.end_headers(); s.wfile.write(data)
        log.append(f"conv {mode} {q['id']} sent {len(data)}"); return
    # an original
    if STATE.get('livefail'): log.append('livefail '+q['id']); s.close_connection=True; s.connection.shutdown(2); return
    data=r14_wav(q); rng=s.headers.get('Range'); a=0; b=len(data)-1
    if rng:
        a,b=rng.replace('bytes=','').split('-'); a=int(a or 0); b=min(int(b),len(data)-1) if b else len(data)-1
        s.send_response(206); s.send_header('Content-Range',f'bytes {a}-{b}/{len(data)}')
    else: s.send_response(200)
    body=data[a:b+1]
    s.send_header('Accept-Ranges','bytes'); s.send_header('Content-Type','audio/wav'); s.send_header('Content-Length',str(len(body))); s.end_headers()
    rate=int(STATE['trickle']) if str(STATE.get('trickle')).isdigit() else 20000; step=2000; i=0
    try:
        while i<len(body):
            if STATE.get('down') or STATE.get('livefail') or STATE.get('gate'):
                log.append(f"trickle {q['id']} cut at {a+i}"); s.close_connection=True; s.connection.shutdown(2); return
            s.wfile.write(body[i:i+step]); s.wfile.flush(); i+=step; time.sleep(step/rate)
    except Exception: pass
def r14_hold(s,q):
    data=r14_wav(q); s.send_response(200); s.send_header('Accept-Ranges','none'); s.send_header('Content-Type','audio/wav'); s.send_header('Content-Length',str(len(data))); s.end_headers()
    try:
        s.wfile.write(data[:44+16000*3]); s.wfile.flush()
        while STATE.get('hold'): time.sleep(0.2)
        s.wfile.write(data[44+16000*3:])
    except Exception: pass
_get3=H.do_GET
def do_GET3(s):
    u=urlparse(s.path); q={k:v[0] for k,v in parse_qs(u.query).items()}
    if u.path=='/__conv':
        mode,_,ids=u.query.partition('&'); STATE['conv']=[mode,[x for x in ids.split(',') if x]] if mode else None
        return s.send_json({'conv':[mode,ids]})
    if u.path in ('/__trickle','/__livefail','/__hangapi'): STATE[u.path[3:]]=(u.query if u.query.isdigit() and u.query!='1' else True) if u.query not in ('','0') else False; return s.send_json({k:v for k,v in STATE.items() if k!='conv'})
    if u.path=='/__hold':
        if u.query: STATE['hold']=True; return r14_hold(s,{'id':u.query})
        STATE['hold']=False; return s.send_json({'hold':False})
    if u.path=='/__swver': STATE['swver']=unquote(u.query); return s.send_json({'swver':STATE['swver']})
    if u.path=='/sw.js' and STATE.get('swver'):
        b=open(os.path.join(ROOT,'sw.js')).read().replace("const VERSION = '","const VERSION = '"+STATE['swver']+"-",1).encode()
        s.send_response(200); s.send_header('Content-Type','text/javascript'); s.send_header('Cache-Control','no-cache'); s.send_header('Content-Length',str(len(b))); s.end_headers(); return s.wfile.write(b)
    if STATE.get('hangapi') and u.path.startswith('/rest/') and 'stream' not in u.path:
        log.append('hung '+u.path)
        while STATE.get('hangapi'): time.sleep(0.2)
    return _get3(s)
H.do_GET=do_GET3
# 1.10: /__studio-burn = Maré's page plus test/studio_burn.js, which signs in, plays and opens Studio by itself (for the
# Studio design's burn-in checker, which loads one address and drives the songs through window.__studio.newSong).
_get4=H.do_GET
def do_GET4(s):
    u=urlparse(s.path)
    if u.path in ('/__studio-burn','/__studio-burn.js'):
        if u.path.endswith('.js'): b=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'studio_burn.js'),'rb').read(); ct='text/javascript'
        else: b=open(os.path.join(ROOT,'index.html')).read().replace('</body>','<script src="/__studio-burn.js"></script>\n</body>').encode(); ct='text/html; charset=utf-8'
        s.send_response(200); s.send_header('Content-Type',ct); s.send_header('Cache-Control','no-cache'); s.send_header('Content-Length',str(len(b))); s.end_headers(); return s.wfile.write(b)
    return _get4(s)
H.do_GET=do_GET4
# 1.10.1 (test_round19): /__gate?502 = the web server works but Navidrome behind it doesn't: every /rest call answers 502 and
# trickling streams are cut (/__gate? = back). /__lock?1 = Navidrome turns every sign-in away (code 40, streams too).
# /__badfile?<id>,… = the stream of these songs is an error message sent with 200 OK. /__halffile?<id>,… = half the file.
_get5=H.do_GET
def do_GET5(s):
    u=urlparse(s.path); q={k:v[0] for k,v in parse_qs(u.query).items()}
    if u.path=='/__gate': STATE['gate']=int(u.query or 0); return s.send_json({'gate':STATE['gate']})
    if u.path=='/__lock': STATE['lock']=u.query=='1'; return s.send_json({'lock':STATE['lock']})
    if u.path in ('/__badfile','/__halffile'): STATE[u.path[3:]]=[x for x in u.query.split(',') if x]; return s.send_json({'ids':u.query})
    if u.path.startswith('/rest/'):
        if STATE.get('gate'):
            log.append('gate '+u.path[6:]); s.send_response(STATE['gate']); s.send_header('Content-Length','0'); s.end_headers(); return
        if STATE.get('lock'):
            log.append('lock '+u.path[6:]); return s.send_json({"subsonic-response":{"status":"failed","version":"1.16.1","error":{"code":40,"message":"Wrong username or password"}}})
        if u.path.startswith('/rest/stream') and q.get('id') in (STATE.get('badfile') or []):
            return s.send_json({"subsonic-response":{"status":"failed","version":"1.16.1","error":{"code":70,"message":"data not found"}}})
        if u.path.startswith('/rest/stream') and q.get('id') in (STATE.get('halffile') or []):
            data=r14_wav(q,0.5); s.send_response(200); s.send_header('Content-Type','audio/wav'); s.send_header('Content-Length',str(len(data))); s.end_headers(); return s.wfile.write(data)
    return _get5(s)
H.do_GET=do_GET5
# 1.11 (test_round20): /__names?1 = a library with credits, labels, genres and years (mock_names.py), /__names?0 = the usual one.
import mock_names
NAMED=mock_names.listens(int(_dt.datetime(2025,3,1,9).timestamp()))
_get6=H.do_GET
def do_GET6(s):
    u=urlparse(s.path); q={k:v[0] for k,v in parse_qs(u.query).items()}
    if u.path=='/__names': STATE['names']=u.query=='1'; return s.send_json({'names':STATE['names']})
    if STATE.get('names') and u.path.startswith('/rest/') and not any(STATE.get(k) for k in ('down','gate','lock','hangapi')) and q.get('t')==hashlib.md5(('secret'+q.get('s','')).encode()).hexdigest():
        m=u.path[6:].replace('.view',''); r=mock_names.answer(m,q,albums)
        if r is not None:
            log.append(m+(' '+q.get('query','')+' '+q.get('songOffset','0') if m=='search3' else ''))
            return s.send_json({"subsonic-response":{"status":"failed","version":"1.16.1",**r}} if 'error' in r else ok(**r))
    return _get6(s)
H.do_GET=do_GET6
_lb6=H.lb
def lb6(s,u):
    if STATE.get('names') and u.path.endswith('/listens'):
        q={k:v[0] for k,v in parse_qs(u.query).items()}; page=[l for l in NAMED if l['listened_at']<int(q.get('max_ts','9999999999'))][:int(q.get('count','25'))]
        return s.send_json({"payload":{"count":len(page),"listens":page}})
    if STATE.get('names') and u.path.endswith('/listening-activity') and 'all_time' in u.query:
        return s.send_json({"payload":{"range":"all_time","listening_activity":[{"time_range":"2025","listen_count":len(NAMED),"from_ts":0,"to_ts":0}]}})
    return _lb6(s,u)
H.lb=lb6
# 1.12 (test_round22, test_round23): /__story?1 = a listening history, from the server's program and from ListenBrainz (mock_story.py says what else can be asked for).
import mock_story, signal
PORT=int(os.environ.get('MARE_MOCK_PORT','8765'))
mock_story.install(H,albums,songs,artists,SID,STATE,log,PORT)
signal.signal(signal.SIGTERM,lambda *a: sys.exit(0))   # so that the real program, if it runs, ends with the mock
ThreadingHTTPServer(('127.0.0.1',PORT),H).serve_forever()
