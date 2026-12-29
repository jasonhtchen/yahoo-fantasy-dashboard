"""Credentials stay under the current Windows profile, outside the repo."""
import os, time, json, tempfile
from pathlib import Path
from getpass import getpass
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from base64 import b64encode

CONFIG = Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / 'YahooFantasyLocal' / '.env'
FIELDS = ('CLIENT_ID','CLIENT_SECRET','REFRESH_TOKEN','REDIRECT_URI')

def save(cfg):
    CONFIG.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=CONFIG.parent,encoding='utf-8',delete=False) as f:
        for k in FIELDS:
            f.write('YAHOO_'+k+'='+cfg[k]+'\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,CONFIG)

def setup():
    print('Use existing Yahoo app details. Input is hidden except callback URL.')
    cfg={k:(input if k=='REDIRECT_URI' else getpass)(k+': ').strip() for k in FIELDS}
    if not all(cfg.values()): raise ValueError('Missing input')
    if CONFIG.exists() and input('Replace local settings? Type YES: ')!='YES': return
    save(cfg)
    print('Saved locally. Now run check_auth.bat')

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args): return None

def read(req):
    with build_opener(NoRedirect).open(req,timeout=35) as r:
        return json.load(r)

class Yahoo:
    def __init__(self):
        cfg=dict(line.split('=',1) for line in CONFIG.read_text(encoding='utf-8-sig').splitlines()
                 if line.startswith('YAHOO_') and '=' in line)
        self.cfg={k:cfg['YAHOO_'+k].strip() for k in FIELDS}
        self.cache={}
        self.refresh()

    def refresh(self):
        c=self.cfg
        auth=b64encode((c['CLIENT_ID']+':'+c['CLIENT_SECRET']).encode()).decode()
        body=urlencode(dict(grant_type='refresh_token',refresh_token=c['REFRESH_TOKEN'],
                             redirect_uri=c['REDIRECT_URI'])).encode()
        req=Request('https://api.login.yahoo.com/oauth2/get_token',data=body,
                    headers={'Authorization':'Basic '+auth,'Content-Type':'application/x-www-form-urlencoded',
                             'Accept':'application/json'})
        try:
            result=read(req)
        except HTTPError as e:
            raise PermissionError('OAuth HTTP '+str(e.code)+' - check callback and latest refresh token') from None
        if result.get('refresh_token') and result['refresh_token']!=c['REFRESH_TOKEN']:
            c['REFRESH_TOKEN']=result['refresh_token']
            save(c)
        self.access=result['access_token']

    def get(self,endpoint):
        if endpoint in self.cache:
            self.hits = getattr(self,'hits',0)+1
            return self.cache[endpoint]
        for i in range(4):
            self.calls = getattr(self,'calls',0)+1
            self.retries = getattr(self,'retries',0)+int(i>0)
            time.sleep(0.4)
            req=Request('https://fantasysports.yahooapis.com/fantasy/v2/'+endpoint+'?format=json',
                        headers={'Authorization':'Bearer '+self.access,'Accept':'application/json'})
            try:
                obj=read(req)
                if endpoint.endswith('/scoreboard'): self.cache[endpoint]=obj
                return obj
            except HTTPError as e:
                if e.code==401 and i==0:
                    self.refresh()
                    continue
                if e.code not in (429,500,502,503,504) or i==3:
                    raise RuntimeError('Yahoo API HTTP '+str(e.code)) from None
                delay=e.headers.get('Retry-After','')
                if delay.isdigit(): time.sleep(int(delay))
            except (URLError,TimeoutError,json.JSONDecodeError):
                if i==3: raise RuntimeError('Yahoo connection/JSON error') from None
            time.sleep(2**(i+1))
